"""Реакции на сообщения мессенджера (SPEC-028, FR-1107…FR-1109).

Одна реакция на пару «сообщение, сотрудник»; выбор другой заменяет прежнюю,
повторное нажатие снимает. Реагируют только на живые обычные сообщения и
только участники чата. Уведомлений и записей в журнале нет.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.messenger.models import MessageReaction
from apps.messenger.services import live, members
from apps.messenger.services.errors import MessengerError

REACTIONS = tuple(MessageReaction.Kind.choices)
KINDS = frozenset(code for code, _ in REACTIONS)


def _check(message, user) -> None:
    if not members.is_member(user, message.chat):
        raise PermissionDenied
    if message.is_system or message.deleted_at is not None:
        raise MessengerError("message_not_reactable", field="message")


def set_reaction(message, user, kind: str):
    """Поставить, заменить или снять реакцию; возвращает код реакции или `None`, если снята."""
    if kind not in KINDS:
        raise MessengerError("reaction_invalid", field="kind")
    _check(message, user)
    with transaction.atomic():
        existing = MessageReaction.objects.filter(message=message, user=user).first()
        if existing is not None and existing.kind == kind:
            existing.delete()
            result = None
        elif existing is not None:
            existing.kind = kind
            existing.save(update_fields=["kind"])
            result = kind
        else:
            MessageReaction.objects.create(message=message, user=user, kind=kind, created_at=timezone.now())
            result = kind
        transaction.on_commit(lambda: live.enqueue(message.chat_id, message.pk, "reaction", owner_id=user.pk))
    return result


def counts_for(messages, viewer) -> dict:
    """Числа реакций и своя реакция по сообщениям: `{message_id: {kind: {count, mine}}}`.

    Один запрос на порцию сообщений; у каждого сообщения присутствуют все пять
    кодов с нулём, чтобы шаблон мог нарисовать панель без добивки.
    """
    ids = [message.pk for message in messages]
    result = {pk: {code: {"count": 0, "mine": False} for code, _ in REACTIONS} for pk in ids}
    if not ids:
        return result
    rows = (MessageReaction.objects.filter(message_id__in=ids)
            .values("message_id", "kind")
            .annotate(count=Count("id"), mine=Count("id", filter=Q(user_id=getattr(viewer, "pk", None)))))
    for row in rows:
        bucket = result.get(row["message_id"])
        if bucket is not None and row["kind"] in bucket:
            bucket[row["kind"]] = {"count": row["count"], "mine": bool(row["mine"])}
    return result


def people_for(message) -> dict:
    """Имена поставивших по кодам реакций: `{kind: [ФИО]}`; порядок — по времени реакции."""
    return people_map([message])[message.pk]


def people_map(messages) -> dict:
    """Имена поставивших по сообщениям одним запросом: `{message_id: {kind: [ФИО]}}`."""
    ids = [message.pk for message in messages]
    result = {pk: {code: [] for code, _ in REACTIONS} for pk in ids}
    if not ids:
        return result
    rows = (MessageReaction.objects.filter(message_id__in=ids)
            .select_related("user").order_by("created_at", "pk"))
    for row in rows:
        bucket = result.get(row.message_id)
        if bucket is not None and row.kind in bucket:
            bucket[row.kind].append(row.user.full_name)
    return result