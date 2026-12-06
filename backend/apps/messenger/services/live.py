"""Рассылка живых обновлений и числа получателей (срез 008, T-8212; CONTRACT-008, 5.1, 5.3, 11.1).

PLAN-008 «Живые обновления и рассылка». Получатели — `members.members(chat)` на момент рассылки без автора
действия (у `read` — включая автора сообщения, чтобы ему ушёл кадр «Прочитали N из M»). Фрагмент рендерится
один раз на класс «роль + право видеть карточки»; одно сообщение `messenger.event` с `counts`, `total`,
`variants` и `meta` уходит в группы `messenger.u.<id>` через слой `publish` (таймаут 2 с). Каждому получателю в
`notify.u.<id>` — `notify.html` с числом пункта меню и OOB-строкой списка. Ошибки слоя и постановки задания
ловятся и пишутся предупреждением `apps.messenger.services.live`; текст сообщения в журнал не попадает.
"""
import asyncio
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core.models import User, UserState
from apps.core.services import permissions
from apps.core.services import text as core_text
from apps.messenger.models import Chat, Message
from apps.messenger.services import members, text as text_service, unread

logger = logging.getLogger(__name__)
PUBLISH_QUEUE = "notify"
PUBLISH_TIMEOUT = 2.0
LAYER_ALIAS = "publish"
ROLE_AUTHOR = "author"
ROLE_READER = "reader"


def group(user_id: int) -> str:
    """Группа слоя сотрудника для кадров беседы."""
    return f"messenger.u.{user_id}"


def enqueue(chat_id: int, message_id, action: str, owner_id=None, recipients=None) -> None:
    """Поставить задание рассылки в очередь `notify`; сбой постановки не ломает действие (FR-661)."""
    try:
        import django_rq

        from apps.messenger import tasks

        queue = django_rq.get_queue(PUBLISH_QUEUE, commit_mode="auto")
        queue.enqueue(tasks.publish_event, chat_id, message_id, action,
                      owner_id=owner_id, recipients=recipients)
    except Exception:
        logger.warning("Рассылка %s чата %s не поставлена в очередь", action, chat_id)


def publish(chat, action: str = "new", message=None, *, owner=None, recipients=None) -> None:
    """Собрать и разослать один кадр `messenger.event` и числа в личные группы (FR-661).

    `chat` и `message` — строка или запись (задание очереди передаёт номера); `owner` — автор действия.
    """
    raw_chat, chat = chat, _record(Chat, chat)
    chat_id = getattr(chat, "pk", None) or (raw_chat if isinstance(raw_chat, int) else None)
    if chat_id is None and recipients is None:
        return
    owner_id = getattr(owner, "pk", owner)
    audience = _audience(chat, owner_id, recipients, action)
    if not audience:
        return
    raw_message, message = message, _record(Message, message)
    message_id = getattr(message, "pk", None) or (raw_message if isinstance(raw_message, int) else None)
    people = _people(audience)
    variants = _variants(chat, message, audience, owner_id, action) if chat is not None else {}
    numbers = unread.counts_for(people.values())
    counts = {str(user_id): values.get(chat_id, 0) for user_id, values in numbers.items()}
    total = max((sum(values.values()) for values in numbers.values()), default=0)
    payload = {
        "type": "messenger.event",
        "chat": chat_id,
        "action": action,
        "message": message_id,
        "owner": owner_id,
        "counts": counts,
        "total": total,
        "variants": variants,
        "meta": {"created_at": (message.created_at if message is not None else timezone.now()).isoformat()},
    }
    messages = {group(user_id): payload for user_id in audience}
    messages.update(_badge_messages(chat, action, audience, numbers=numbers, people=people))
    _send_groups(messages)


def _record(model, value):
    """Запись по объекту или номеру; `None` и несуществующий номер — `None`."""
    if value is None or hasattr(value, "pk"):
        return value
    try:
        return model.objects.filter(pk=int(value)).first()
    except (TypeError, ValueError):
        return None


def _audience(chat, owner_id, recipients, action) -> list[int]:
    """Получатели на момент рассылки: готовый список (удаление) или текущий состав по правилу действия."""
    if recipients is not None:
        return [int(item) for item in recipients if item is not None and int(item) != owner_id]
    if chat is None:
        return []
    try:
        everyone = sorted(members.members(chat))
    except Exception:
        return []
    allowed = set(User.objects.filter(pk__in=everyone, state=UserState.ACTIVE)
                  .values_list("pk", flat=True))
    if action == "read":
        return [user_id for user_id in everyone if user_id in allowed]
    return [user_id for user_id in everyone if user_id in allowed and user_id != owner_id]


def _people(user_ids) -> dict[int, User]:
    """Сотрудники получателей пачкой: `{номер: запись}` — одним запросом на всю рассылку (T-8304)."""
    ids = {int(user_id) for user_id in user_ids if user_id is not None}
    if not ids:
        return {}
    return {person.pk: person for person in User.objects.filter(pk__in=ids)}


def variant_key(role: str, link_staff: bool, can_create_task: bool) -> str:
    """Ключ кадра: роль, ссылка на карточки и (только при праве) возможность ставить задачу."""
    return f"{role}:{1 if link_staff else 0}" + (":1" if can_create_task else "")


def _variants(chat, message, audience, owner_id, action: str = "new") -> dict:
    """Фрагмент один раз на класс «роль + link_staff»: не больше четырёх вариантов (FR-661)."""
    variants = {}
    for user_id, person in _people(audience).items():
        role = ROLE_AUTHOR if user_id == owner_id else ROLE_READER
        link_staff = permissions.has_permission(person, "staff.view")
        can_create_task = permissions.has_permission(person, "tasks.use")
        key = variant_key(role, link_staff, can_create_task)
        if key not in variants:
            variants[key] = _frame(chat, message, person, role, link_staff, action,
                                   can_create_task=can_create_task)
    return variants


def _frame(chat, message, person, role: str, link_staff: bool, action: str = "new",
           *, can_create_task: bool = False) -> str:
    """HTML кадра: сообщение с учётом роли и права на карточки; у `read` — ещё строка «Прочитали N из M»."""
    body = ""
    if message is not None:
        body = text_service.render_plain(message.text, link_staff=link_staff, chat=chat, viewer=person)
    from apps.messenger.services import reactions as reaction_service
    from apps.messenger.services import reminders as reminder_service

    reaction_counts = reaction_service.counts_for([message], person)[message.pk] if message is not None else {}
    reaction_people = reaction_service.people_map([message])[message.pk] if message is not None else {}
    reminder = None
    if message is not None and not message.is_system:
        reminder = reminder_service.pending_for(person, [message.pk]).get(message.pk)
    reminder_item = None
    if message is not None:
        reminder_item = {
            "message": message, "reminder": reminder, "reminder_custom": "", "reminder_error": "",
            "reminder_presets": [(key, label) for key, (label, _minutes) in reminder_service.PRESETS.items()],
        }
    html = render_to_string("messenger/_frame_message.html", {
        "chat": chat, "message": message, "body_html": body, "role": role, "viewer": person,
        "can_create_task": can_create_task, "reaction_counts": reaction_counts,
        "reaction_people": reaction_people, "reaction_choices": reaction_service.REACTIONS,
        "can_react": bool(message is not None and not message.is_system and message.deleted_at is None),
        "reminder_item": reminder_item})
    if action == "read":
        from apps.messenger.services import read

        own = read.last_own(chat, person)
        readers, audience = read.line(chat, own)
        if own is not None and audience:
            html += render_to_string("messenger/_read_line_frame.html",
                                     {"text": f"Прочитали {readers} из {audience}"})
    return html


def _badge_messages(chat, action, audience, *, numbers=None, people=None) -> dict:
    """Сообщения `notify.html` каждому получателю: число пункта меню и OOB-строка списка (11.3, FR-660).

    Числа считаются пачкой (`unread.counts_for`), превью — один раз, все сообщения уходят одним вызовом
    слоя вместе с кадром беседы: работа не растёт с числом получателей по числу вызовов (T-8304).
    """
    if action == "chat_delete" or chat is None:
        return {}
    from apps.notify.services import live as notify_live

    people = people if people is not None else _people(audience)
    if not people:
        return {}
    if numbers is None:
        numbers = unread.counts_for(people.values())
    preview = _preview(chat)
    messages = {}
    for user_id in people:
        per_chat = numbers.get(user_id, {})
        html = render_to_string("messenger/_badge.html", {
            "chat": chat, "count": per_chat.get(chat.pk, 0), "total": sum(per_chat.values()),
            "preview": preview})
        messages[notify_live.group(user_id)] = {"type": "notify.html", "html": html}
    return messages


def _preview(chat) -> str:
    """Превью последнего неудалённого сообщения — как в списке чатов (snippet 100)."""
    last = (Message.objects.filter(chat=chat, deleted_at__isnull=True)
            .order_by("-created_at", "-id").values_list("text", flat=True).first())
    return core_text.snippet(last or "", 100)


def _send_groups(messages: dict) -> None:
    """Отправить сообщения слоя `publish`; таймаут 2 с, ошибки — предупреждением, без текста переписки."""
    if not messages:
        return
    layer = get_channel_layer(LAYER_ALIAS)

    async def guarded():
        async def fanout():
            await asyncio.gather(*[layer.group_send(group_name, message)
                                   for group_name, message in messages.items()])

        await asyncio.wait_for(fanout(), timeout=PUBLISH_TIMEOUT)

    try:
        async_to_sync(guarded)()
    except Exception as error:  # noqa: BLE001 — сбой слоя не отменяет сохранение
        logger.warning("Рассылка мессенджера не доставлена (%s): %s", type(error).__name__, error)