"""Служба отсутствий: создание, правка, отмена, решение (SPEC-025, FR-1039…FR-1047)."""
from datetime import date

from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core import events
from apps.core.services import audit, permissions
from apps.org.models import Absence, AbsenceType

from . import approvers
from .errors import OrgError

DURATION_LIMIT = 366


def _lock(user_id: int) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"org:absence:user:{user_id}"])


def _validate_dates(start_date, end_date) -> None:
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise OrgError("dates_required", "Укажите даты начала и окончания.")
    if end_date < start_date:
        raise OrgError("dates_order", "Дата окончания не может быть раньше начала.")
    if (end_date - start_date).days + 1 > DURATION_LIMIT:
        raise OrgError("too_long", f"Отсутствие — не больше {DURATION_LIMIT} дней.")


def _overlap(user_id, start_date, end_date, *, exclude_pk=None):
    query = Absence.objects.filter(user_id=user_id, state__in=(Absence.State.PENDING, Absence.State.APPROVED),
                                  start_date__lte=end_date, end_date__gte=start_date).filter(
        Q(legacy_stage__isnull=True) | Q(legacy_stage=Absence.LegacyStage.FINAL))
    if exclude_pk is not None:
        query = query.exclude(pk=exclude_pk)
    if query.exists():
        raise OrgError("overlap", "На эти даты уже есть отсутствие.")


def _type(type_code):
    kind = AbsenceType.objects.filter(code=type_code, active=True, system=False).first()
    if kind is None:
        raise OrgError("type_unknown", "Выберите тип отсутствия.")
    return kind


def _audit_after(row):
    return {"start_date": str(row.start_date), "end_date": str(row.end_date),
            "state": row.state, "version": row.version}


def _publish(action, row, actor):
    events.publish(action, absence_id=row.pk, user_id=row.user_id,
                   actor_id=actor.pk if actor else None, version=row.version)


def _notify(kind_suffix, row, user_ids):
    from apps.core.extensions import Draft
    from apps.notify.services import dispatch

    ids = sorted({int(pk) for pk in user_ids if pk})
    if not ids:
        return
    ref = f"org.absence:{row.pk}:{row.version}:{kind_suffix}"
    code = f"org.absence_{kind_suffix}"
    drafts = [Draft(user_id=pk, text="Заявка на отсутствие" if kind_suffix in ("requested", "created")
                    else "Решение по заявке", url=f"/absences/{row.pk}/", object_ref=ref) for pk in ids]
    dispatch.create_once(code, drafts)


class ReleaseProgress:
    """Прогресс возврата заявок одной эпохи отсутствия."""

    def __init__(self, absence_id, epoch):
        self.absence_id, self.epoch = absence_id, epoch

    def is_done(self, ticket_id):
        from apps.org.models import AbsenceReleaseTicket

        return AbsenceReleaseTicket.objects.filter(
            absence_id=self.absence_id, epoch=self.epoch, ticket_id=ticket_id).exists()

    def mark_done(self, ticket_id, outcome="returned"):
        from apps.org.models import AbsenceReleaseTicket

        AbsenceReleaseTicket.objects.get_or_create(
            absence_id=self.absence_id, epoch=self.epoch, ticket_id=ticket_id,
            defaults={"outcome": outcome})


def apply_activation(absence_id):
    """Вернуть открытые заявки, если отсутствие действует сегодня; идемпотентно по эпохе."""
    from apps.servicedesk.services import distribution

    row = Absence.objects.get(pk=absence_id)
    today = timezone.localdate()
    if (row.state != Absence.State.APPROVED or row.legacy_stage == Absence.LegacyStage.PRELIMINARY
            or not (row.start_date <= today <= row.end_date)):
        return 0
    if row.release_applied_epoch == row.release_epoch:
        return 0
    progress = ReleaseProgress(row.pk, row.release_epoch)

    def still_valid():
        return Absence.objects.filter(
            pk=row.pk, version=row.version, release_epoch=row.release_epoch,
            state=Absence.State.APPROVED, start_date__lte=today, end_date__gte=today,
        ).filter(Q(legacy_stage__isnull=True) | Q(legacy_stage=Absence.LegacyStage.FINAL)).exists()

    processed = distribution.release_for_user(
        row.user_id, row.end_date, epoch=row.release_epoch, absence_id=row.pk, progress=progress,
        still_valid=still_valid)
    updated = Absence.objects.filter(
        pk=row.pk, version=row.version, release_epoch=row.release_epoch).update(
        release_applied_at=timezone.now(), release_applied_epoch=row.release_epoch)
    if updated:
        events.publish("availability.changed", user_id=row.user_id, until=row.end_date.isoformat(),
                       source="absence", absence_id=row.pk, epoch=row.release_epoch,
                       actor_id=row.author_id)
    return processed


def reset_activation(absence_id):
    """Сбросить прогресс и начать новую эпоху при потере текущего покрытия; повтор идемпотентен."""
    Absence.objects.filter(pk=absence_id).filter(
        Q(release_applied_at__isnull=False) | Q(release_applied_epoch__isnull=False)).update(
        release_applied_at=None, release_applied_epoch=None,
        release_epoch=F("release_epoch") + 1)


def create(actor, *, user, type_code, start_date, end_date, reason="", ip=None):
    """Создать отсутствие; отпуск/командировка всегда pending (FR-1041)."""
    if not approvers.can_create_for(actor, user):
        raise OrgError("forbidden", "Нет права создать отсутствие этому сотруднику.")
    _validate_dates(start_date, end_date)
    kind = _type(type_code)
    reason = (reason or "").strip()
    if len(reason) > 500:
        raise OrgError("reason_long", "Причина — не больше 500 знаков.")
    with transaction.atomic():
        _lock(user.pk)
        _overlap(user.pk, start_date, end_date)
        pending = kind.requires_approval
        if pending and not approvers.eligible_approvers(user, author=actor):
            raise OrgError("no_approver", "Нет согласующего: назначьте руководителя.")
        now = timezone.now()
        row = Absence.objects.create(
            user=user, type=kind, start_date=start_date, end_date=end_date,
            state=Absence.State.PENDING if pending else Absence.State.APPROVED,
            author=actor, reason=reason, decided_at=None if pending else now,
            version=1, created_at=now, updated_at=now,
        )
        audit.record("absence.created", actor=actor, object_type="absence", object_id=row.pk,
                     after=_audit_after(row), ip=ip)
        _publish("org.absence_created", row, actor)
        if pending:
            recipients = [person.pk for person in approvers.eligible_approvers(user, author=actor)]
            transaction.on_commit(lambda: _notify("requested", row, recipients))
        if actor.pk != user.pk:
            transaction.on_commit(lambda: _notify("created", row, [user.pk]))
        transaction.on_commit(lambda pk=row.pk: apply_activation(pk))
    return row


def _locked(pk):
    return Absence.objects.select_for_update().get(pk=pk)


def _refuse_preliminary(row):
    if row.legacy_stage == Absence.LegacyStage.PRELIMINARY:
        raise OrgError("legacy_preliminary", "Предварительная копия старой отметки ещё не готова к правке.")


def _can_edit(actor, row):
    if row.state == Absence.State.PENDING:
        return actor.pk in (row.user_id, row.author_id)
    return (actor.pk in (row.user_id, row.author_id)
            or permissions.has_permission(actor, "org.manage"))


def _can_cancel(actor, row):
    return (actor.pk in (row.user_id, row.author_id)
            or permissions.has_permission(actor, "org.manage"))


def can_edit(actor, row):
    return _can_edit(actor, row)


def can_cancel(actor, row):
    return _can_cancel(actor, row)


def update(actor, absence, *, version, type_code, start_date, end_date, reason="", ip=None):
    """Изменить отсутствие; правка согласованного отпуска/командировки возвращает на согласование."""
    _validate_dates(start_date, end_date)
    kind = _type(type_code)
    reason = (reason or "").strip()
    if len(reason) > 500:
        raise OrgError("reason_long", "Причина — не больше 500 знаков.")
    with transaction.atomic():
        _lock(absence.user_id)
        row = _locked(absence.pk)
        if row.version != version:
            raise OrgError("stale_version", "Запись изменилась; обновите страницу.")
        _refuse_preliminary(row)
        if not _can_edit(actor, row):
            raise OrgError("forbidden", "Нет права изменить отсутствие.")
        if row.state in (Absence.State.REJECTED, Absence.State.CANCELLED):
            raise OrgError("immutable", "Отклонённую или отменённую запись изменить нельзя.")
        _overlap(row.user_id, start_date, end_date, exclude_pk=row.pk)
        previous_state, previous_requires = row.state, row.type.requires_approval
        today = timezone.localdate()
        old_covers = previous_state == Absence.State.APPROVED and row.start_date <= today <= row.end_date
        pending = kind.requires_approval and (
            row.state == Absence.State.PENDING or row.state == Absence.State.APPROVED)
        row.type, row.start_date, row.end_date, row.reason = kind, start_date, end_date, reason
        row.state = Absence.State.PENDING if pending else Absence.State.APPROVED
        new_covers = row.state == Absence.State.APPROVED and row.start_date <= today <= row.end_date
        if old_covers != new_covers:
            row.release_epoch += 1
            row.release_applied_at, row.release_applied_epoch = None, None
        if row.state == Absence.State.PENDING:
            row.approver, row.decided_at, row.decision_comment = None, None, ""
        elif previous_state != Absence.State.APPROVED or previous_requires:
            row.approver, row.decided_at, row.decision_comment = None, timezone.now(), ""
        row.version += 1
        row.updated_at = timezone.now()
        row.save(update_fields=["type", "start_date", "end_date", "reason", "state", "approver",
                                "decided_at", "decision_comment", "version", "updated_at",
                                "release_epoch", "release_applied_at", "release_applied_epoch"])
        audit.record("absence.updated", actor=actor, object_type="absence", object_id=row.pk,
                     after=_audit_after(row), ip=ip)
        _publish("org.absence_changed", row, actor)
        recipients = [person.pk for person in approvers.eligible_approvers(row.user, author=row.author)]
        if actor.pk != row.user_id:
            recipients.append(row.user_id)
        transaction.on_commit(lambda: _notify("changed", row, recipients))
        transaction.on_commit(lambda pk=row.pk: apply_activation(pk))
    return row


def cancel(actor, absence, *, version, ip=None):
    with transaction.atomic():
        _lock(absence.user_id)
        row = _locked(absence.pk)
        if row.version != version:
            raise OrgError("stale_version", "Запись изменилась; обновите страницу.")
        _refuse_preliminary(row)
        if not _can_cancel(actor, row):
            raise OrgError("forbidden", "Нет права отменить отсутствие.")
        if row.state in (Absence.State.REJECTED, Absence.State.CANCELLED):
            raise OrgError("immutable", "Запись уже закрыта.")
        row.state = Absence.State.CANCELLED
        row.version += 1
        row.updated_at = timezone.now()
        row.save(update_fields=["state", "version", "updated_at"])
        audit.record("absence.cancelled", actor=actor, object_type="absence", object_id=row.pk,
                     after=_audit_after(row), ip=ip)
        _publish("org.absence_cancelled", row, actor)
        if row.type.requires_approval or row.approver_id:
            recipients = [person.pk for person in approvers.eligible_approvers(row.user, author=row.author)]
            if row.approver_id:
                recipients.append(row.approver_id)
        else:
            recipients = []
        if actor.pk != row.user_id:
            recipients.append(row.user_id)
        if row.author_id and actor.pk != row.author_id:
            recipients.append(row.author_id)
        transaction.on_commit(lambda: _notify("cancelled", row, recipients))
        transaction.on_commit(lambda pk=row.pk: reset_activation(pk))
    return row


def decide(actor, absence, *, version, approve, comment="", ip=None):
    comment = (comment or "").strip()
    if len(comment) > 500:
        raise OrgError("comment_long", "Комментарий — не больше 500 знаков.")
    if not approve and not comment:
        raise OrgError("comment_required", "При отклонении нужен комментарий.")
    with transaction.atomic():
        _lock(absence.user_id)
        row = _locked(absence.pk)
        if row.version != version:
            raise OrgError("stale_version", "Запись изменилась; обновите страницу.")
        _refuse_preliminary(row)
        if row.state != Absence.State.PENDING:
            raise OrgError("already_decided", "По заявке уже принято решение.")
        if not approvers.can_decide(actor, row):
            raise OrgError("forbidden", "Вы не входите в согласующие.")
        row.state = Absence.State.APPROVED if approve else Absence.State.REJECTED
        row.approver = actor
        row.decided_at = timezone.now()
        row.decision_comment = comment
        row.version += 1
        row.updated_at = row.decided_at
        row.save(update_fields=["state", "approver", "decided_at", "decision_comment", "version", "updated_at"])
        audit.record("absence.approved" if approve else "absence.rejected", actor=actor,
                     object_type="absence", object_id=row.pk, after=_audit_after(row), ip=ip)
        _publish("org.absence_decided", row, actor)
        recipients = [row.user_id]
        if row.author_id and row.author_id != row.user_id:
            recipients.append(row.author_id)
        transaction.on_commit(lambda: _notify("decided", row, recipients))
        if approve:
            transaction.on_commit(lambda pk=row.pk: apply_activation(pk))
    return row


def resync_pending(user_ids=None):
    """Пересчитать допустимых согласующих для всех незавершённых заявок порциями."""
    total, last = 0, 0
    while True:
        chunk = list(Absence.objects.filter(state=Absence.State.PENDING, pk__gt=last)
                     .order_by("pk").only("pk", "version", "user_id", "author_id")[:200])
        if not chunk:
            return total
        index = approvers._index()
        for row in chunk:
            recipients = [item["pk"] for item in approvers._eligible(index, row.user_id, row.author_id)]
            _notify("requested", row, recipients)
        total += len(chunk)
        last = chunk[-1].pk
