"""Недельные рабочие отчёты: получатели, создание, правка, решение (SPEC-026, FR-1059…FR-1065)."""
from datetime import date, datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core import events
from apps.core.extensions import Draft
from apps.core.services import audit, permissions
from apps.notify.services import dispatch as notify_dispatch
from apps.org.models import Unit, WorkReport, WorkReportRecipient, WorkReportSettings
from apps.org.services import approvers, dates
from apps.org.services.errors import OrgError

MOSCOW = timezone.get_default_timezone()


def _now(value=None):
    return value or timezone.now()


def _validate_week(week_start) -> tuple[date, date]:
    if not isinstance(week_start, date) or week_start.weekday() != 0:
        raise OrgError("week_not_monday", "Неделя отчёта начинается с понедельника.")
    return week_start, week_start + timedelta(days=7)


def _validate_text(text, plans):
    text = (text or "").strip()
    plans = (plans or "").strip()
    if not text:
        raise OrgError("text_required", "Текст отчёта не может быть пустым.")
    if len(text) > 10_000:
        raise OrgError("text_too_long", "Текст отчёта длиннее 10 000 знаков.")
    if len(plans) > 5_000:
        raise OrgError("plans_too_long", "Планы длиннее 5 000 знаков.")
    return text, plans


def settings_row() -> WorkReportSettings:
    return WorkReportSettings.objects.get(pk=1)


def save_settings(actor, *, text_retention_months: int, history_retention_months: int) -> WorkReportSettings:
    """Изменить сроки хранения (FR-1070); значения проверяются и журналируются."""
    if not 1 <= int(text_retention_months) <= 120 or not 12 <= int(history_retention_months) <= 120:
        raise OrgError("settings_range", "Срок текста — 1–120 месяцев, истории — 12–120 месяцев.")
    with transaction.atomic():
        row = WorkReportSettings.objects.select_for_update().get(pk=1)
        before = {"text_retention_months": row.text_retention_months,
                  "history_retention_months": row.history_retention_months}
        row.text_retention_months = int(text_retention_months)
        row.history_retention_months = int(history_retention_months)
        row.updated_by = actor
        row.updated_at = timezone.now()
        row.save(update_fields=["text_retention_months", "history_retention_months", "updated_by", "updated_at"])
        after = {"text_retention_months": row.text_retention_months,
                 "history_retention_months": row.history_retention_months}
        audit.record("report.settings_changed", actor=actor, object_type="report_settings", object_id=row.pk,
                     before=before, after=after)
    return row


def recipients_for(employee) -> list[dict]:
    """Получатели отчёта с основанием и узлом (FR-1061)."""
    rows = approvers.eligible_with_basis(employee)
    unit_ids = {row["unit_id"] for row in rows if row["unit_id"] is not None}
    units = Unit.objects.in_bulk(unit_ids)
    return [{"user": row["user"], "basis": row["basis"], "unit": units.get(row["unit_id"])}
            for row in rows]


def recipients_for_many(employee_ids) -> dict[int, list[dict]]:
    """То же для набора авторов одним индексом: без запроса на сотрудника."""
    rows = approvers.eligible_with_basis_many(employee_ids)
    unit_ids = {row["unit_id"] for items in rows.values() for row in items if row["unit_id"] is not None}
    units = Unit.objects.in_bulk(unit_ids)
    return {
        employee_id: [{"user": row["user"], "basis": row["basis"], "unit": units.get(row["unit_id"])}
                      for row in items]
        for employee_id, items in rows.items()
    }


def _audit(code, row, actor, *, before=None, after=None):
    audit.record(code, actor=actor, object_type="work_report", object_id=row.pk,
                 before=before, after=after)


def _notify_submitted(report, recipient_ids, version):
    def send():
        drafts = [Draft(user_id=user_id, text="Рабочий отчёт", url=f"/reports/{report.pk}/",
                        object_ref=f"org.report:{report.pk}:submitted:{version}")
                  for user_id in recipient_ids]
        notify_dispatch.create_once("org.report_submitted", drafts)

    transaction.on_commit(send, robust=True)


def _notify_confirmed(report, author_id, version):
    def send():
        notify_dispatch.create_once("org.report_confirmed", [Draft(
            user_id=author_id, text="Рабочий отчёт подтверждён", url=f"/reports/{report.pk}/",
            object_ref=f"org.report:{report.pk}:confirmed:{version}")])

    transaction.on_commit(send, robust=True)


def create(author, *, week_start, text, plans="", version=0, now=None) -> WorkReport:
    """Создать отчёт за завершённую неделю с неизменяемым снимком получателей."""
    if version != 0:
        raise OrgError("stale_version", "Состояние изменилось: обновите форму.")
    week_start, week_end = _validate_week(week_start)
    text, plans = _validate_text(text, plans)
    moment = _now(now)
    today = moment.astimezone(MOSCOW).date()
    if week_end > today:
        raise OrgError("week_not_finished", "Неделя ещё не закончилась: отчёт сдают после неё.")
    if dates.add_months(week_end, settings_row().text_retention_months) <= today:
        raise OrgError("week_expired", "Срок хранения текста за эту неделю истёк.")
    deadline = datetime.combine(week_end, time(12, 0), tzinfo=MOSCOW)
    recipients = recipients_for(author)
    try:
        with transaction.atomic():
            row = WorkReport.objects.create(
                author=author, week_start=week_start, week_end_exclusive=week_end, text=text, plans=plans,
                submitted_at=moment, is_late=moment > deadline, version=1)
            WorkReportRecipient.objects.bulk_create(
                [WorkReportRecipient(report=row, user=item["user"], basis=item["basis"], unit=item["unit"])
                 for item in recipients])
            _audit("report.submitted", row, author, after={
                "week_start": week_start.isoformat(), "week_end_exclusive": week_end.isoformat(),
                "is_late": row.is_late, "recipients": len(recipients)})
            events.publish("org.report_submitted", report_id=row.pk, author_id=author.pk, version=row.version,
                           recipient_ids=[item["user"].pk for item in recipients])
            _notify_submitted(row, [item["user"].pk for item in recipients], row.version)
    except IntegrityError:
        raise OrgError("already_submitted", "Отчёт за эту неделю уже сдан.") from None
    return row


def update(report, *, actor, version, text, plans="", now=None) -> WorkReport:
    """Править сданный отчёт автором; снимок получателей не меняется."""
    text, plans = _validate_text(text, plans)
    with transaction.atomic():
        row = WorkReport.objects.select_for_update().select_related("author").get(pk=report.pk)
        if row.author_id != actor.pk:
            raise OrgError("not_author", "Править отчёт может только автор.")
        if row.version != version:
            raise OrgError("stale_version", "Состояние изменилось: обновите форму.")
        if row.state != WorkReport.State.SUBMITTED:
            raise OrgError("already_confirmed", "Подтверждённый отчёт нельзя править.")
        if row.text_cleared_at is not None:
            raise OrgError("text_cleared", "Текст отчёта уже очищен по сроку хранения.")
        before = {"version": row.version}
        row.text, row.plans = text, plans
        row.version += 1
        row.updated_at = _now(now)
        row.save(update_fields=["text", "plans", "version", "updated_at"])
        after = {"version": row.version}
        _audit("report.updated", row, actor, before=before, after=after)
        events.publish("org.report_updated", report_id=row.pk, author_id=row.author_id, version=row.version)
    return row


def _current(actor) -> bool:
    return getattr(actor, "state", None) in ("active", "blocked")


def can_view(actor, report) -> bool:
    """Автор, получатель снимка, текущий допустимый получатель или `org.manage`."""
    if not _current(actor):
        return False
    if actor.pk == report.author_id:
        return True
    if permissions.has_permission(actor, "org.manage"):
        return True
    if WorkReportRecipient.objects.filter(report_id=report.pk, user=actor).exists():
        return True
    return any(item["user"].pk == actor.pk for item in recipients_for(report.author))


def can_confirm(actor, report) -> bool:
    """Административное право само по себе не даёт решения; нужно быть получателем."""
    if not _current(actor) or actor.pk == report.author_id:
        return False
    if report.state != WorkReport.State.SUBMITTED or report.text_cleared_at is not None:
        return False
    if WorkReportRecipient.objects.filter(report_id=report.pk, user=actor).exists():
        return True
    return any(item["user"].pk == actor.pk for item in recipients_for(report.author))


def visible_reports(actor):
    """Отчёты, видимые сотруднику: автор, снимок, текущие получатели или `org.manage`."""
    base = WorkReport.objects.select_related("author")
    if not _current(actor):
        return base.none()
    if permissions.has_permission(actor, "org.manage"):
        return base
    visible_ids = set(base.filter(Q(author=actor) | Q(recipients__user=actor)).values_list("pk", flat=True))
    authors = list(base.exclude(pk__in=visible_ids).values_list("author_id", flat=True).distinct())
    mapping = recipients_for_many(authors) if authors else {}
    current_authors = [author_id for author_id, items in mapping.items()
                       if any(item["user"].pk == actor.pk for item in items)]
    return base.filter(Q(pk__in=visible_ids) | Q(author_id__in=current_authors)).distinct()


def last_completed_week(moment=None) -> date:
    """Понедельник последней завершённой недели по Москве."""
    today = _now(moment).astimezone(MOSCOW).date()
    return today - timedelta(days=today.weekday() + 7)


def _week_start_value(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def is_due(user, week_start, now=None) -> bool:
    """Обязан ли сотрудник сдать отчёт за неделю по FR-1066/FR-1067."""
    from apps.core.models import User
    from apps.org.models import Membership

    if not isinstance(user, User):
        user = User.objects.filter(pk=user).first()
    if user is None or user.state != "active":
        return False
    start = _week_start_value(week_start)
    if start != last_completed_week(now):
        return False
    cutoff = datetime.combine(start + timedelta(days=7), time(0), tzinfo=MOSCOW)
    if user.activated_at is None or user.activated_at >= cutoff:
        return False
    if not Membership.objects.filter(user=user, created_at__lt=cutoff).exists():
        return False
    if WorkReport.objects.filter(author=user, week_start=start).exists():
        return False
    return bool(recipients_for(user))


def due_user_ids(now=None) -> list[int]:
    """Номера сотрудников, которым нужно напомнить о последней завершённой неделе (без N+1)."""
    from apps.core.models import User
    from apps.org.models import Membership

    start = last_completed_week(now)
    cutoff = datetime.combine(start + timedelta(days=7), time(0), tzinfo=MOSCOW)
    candidates = set(User.objects.filter(state="active", activated_at__lt=cutoff)
                     .values_list("pk", flat=True))
    candidates &= set(Membership.objects.filter(user_id__in=candidates, created_at__lt=cutoff)
                      .values_list("user_id", flat=True).distinct())
    if not candidates:
        return []
    mapping = recipients_for_many(candidates)
    reported = set(WorkReport.objects.filter(week_start=start, author_id__in=candidates)
                   .values_list("author_id", flat=True))
    return sorted(user_id for user_id in candidates if user_id not in reported and mapping.get(user_id))


def confirm(report, *, actor, version, rating, comment="", now=None) -> WorkReport:
    """Подтвердить отчёт одним получателем; первое решение окончательно для версии."""
    if rating not in WorkReport.Rating.values:
        raise OrgError("rating_invalid", "Неизвестная оценка отчёта.")
    comment = (comment or "").strip()
    if len(comment) > 500:
        raise OrgError("comment_too_long", "Комментарий длиннее 500 знаков.")
    with transaction.atomic():
        row = WorkReport.objects.select_for_update().select_related("author").get(pk=report.pk)
        if row.version != version:
            raise OrgError("stale_version", "Состояние изменилось: обновите форму.")
        if row.state == WorkReport.State.CONFIRMED:
            raise OrgError("already_confirmed", "Отчёт уже подтверждён.")
        if row.state != WorkReport.State.SUBMITTED:
            raise OrgError("not_submitted", "Отчёт нельзя подтвердить.")
        if row.text_cleared_at is not None:
            raise OrgError("text_cleared", "Текст отчёта уже очищен по сроку хранения.")
        if not can_confirm(actor, row):
            raise OrgError("not_recipient", "Подтверждать отчёт может только его получатель.")
        row.state = WorkReport.State.CONFIRMED
        row.confirmer = actor
        row.confirmed_at = _now(now)
        row.rating = rating
        row.comment = comment
        row.version += 1
        row.updated_at = row.confirmed_at
        row.save(update_fields=["state", "confirmer", "confirmed_at", "rating", "comment", "version", "updated_at"])
        new_version = row.version
        _audit("report.confirmed", row, actor, after={"rating": rating, "version": new_version,
                                                       "confirmed_at": row.confirmed_at.isoformat()})
        events.publish("org.report_confirmed", report_id=row.pk, author_id=row.author_id, version=new_version,
                       rating=rating)
        _notify_confirmed(row, row.author_id, new_version)
    return row


def reopen(report, *, actor, version, now=None) -> WorkReport:
    """Отменить подтверждение: подтвердивший или `org.manage`; комментарий очищается."""
    with transaction.atomic():
        row = WorkReport.objects.select_for_update().select_related("author").get(pk=report.pk)
        if row.version != version:
            raise OrgError("stale_version", "Состояние изменилось: обновите форму.")
        if row.state != WorkReport.State.CONFIRMED:
            raise OrgError("not_confirmed", "Отчёт ещё не подтверждён.")
        if row.text_cleared_at is not None:
            raise OrgError("text_cleared", "Текст отчёта уже очищен по сроку хранения.")
        if actor.pk != row.confirmer_id and not permissions.has_permission(actor, "org.manage"):
            raise OrgError("not_confirmer", "Отменить подтверждение может подтвердивший или администратор.")
        before = {"confirmer_id": row.confirmer_id, "rating": row.rating, "version": row.version,
                  "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None}
        row.state = WorkReport.State.SUBMITTED
        row.confirmer = None
        row.confirmed_at = None
        row.rating = WorkReport.Rating.NONE
        row.comment = ""
        row.version += 1
        row.updated_at = _now(now)
        row.save(update_fields=["state", "confirmer", "confirmed_at", "rating", "comment", "version", "updated_at"])
        new_version = row.version
        _audit("report.reopened", row, actor, before=before, after={"version": new_version})
        events.publish("org.report_reopened", report_id=row.pk, author_id=row.author_id, version=new_version)
    return row

def _active_candidates(week_start):
    from apps.core.models import User
    from apps.org.models import Membership

    cutoff = datetime.combine(week_start + timedelta(days=7), time(0), tzinfo=MOSCOW)
    ids = set(User.objects.filter(state="active", activated_at__lt=cutoff).values_list("pk", flat=True))
    ids &= set(Membership.objects.filter(user_id__in=ids, created_at__lt=cutoff)
               .values_list("user_id", flat=True).distinct())
    return ids, cutoff


def subordinate_ids(actor) -> set[int]:
    """Авторы, для которых `actor` — текущий получатель (или все для `org.manage`)."""
    week = last_completed_week()
    ids, _cutoff = _active_candidates(week)
    if not ids:
        return set()
    if permissions.has_permission(actor, "org.manage"):
        return ids
    mapping = recipients_for_many(ids)
    return {user_id for user_id, items in mapping.items() if any(item["user"].pk == actor.pk for item in items)}


def missing_for_week(actor, week_start=None):
    """Действующие сотрудники без отчёта за последнюю завершённую неделю (FR-1066)."""
    from apps.core.models import User

    week_start = week_start or last_completed_week()
    if week_start != last_completed_week() or not _current(actor):
        return []
    ids, _cutoff = _active_candidates(week_start)
    if not ids:
        return []
    allowed = subordinate_ids(actor)
    if not allowed:
        return []
    reported = set(WorkReport.objects.filter(week_start=week_start, author_id__in=allowed)
                   .values_list("author_id", flat=True))
    return list(User.objects.filter(pk__in=allowed - reported).select_related("photo").order_by("full_name", "pk"))
