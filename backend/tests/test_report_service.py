"""Срез 026, этап 2: служба рабочих отчётов (SPEC-026, FR-1059…FR-1065)."""
import json
import uuid
from datetime import date, datetime

import pytest
from django.utils import timezone

from apps.core import events
from apps.org.services import reports
from apps.org.services.errors import OrgError
from tests import support, support_org

pytestmark = pytest.mark.django_db

MOSCOW = timezone.get_default_timezone()
START = date(2026, 11, 23)
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=MOSCOW)


def _pair(state="active"):
    tree = support_org.make_tree({f"Отдел {uuid.uuid4().hex[:6]}": {}})
    unit = next(iter(tree.values()))
    author, head = support.make_employee(), support.make_employee(state=state)
    support_org.make_member(author, unit)
    support_org.make_member(head, unit, mark="head")
    return author, head


def _create(author, *, week_start=START, text="Сделано", now=NOW):
    return reports.create(author, week_start=week_start, text=text, plans="Планы", now=now)


def test_week_bounds_monday_and_noon():
    author, _head = _pair()
    on_time = _create(author, now=datetime(2026, 11, 30, 11, 59, tzinfo=MOSCOW))
    assert on_time.is_late is False
    assert on_time.week_end_exclusive == date(2026, 11, 30)

    exact = _create(support.make_employee(), now=datetime(2026, 11, 30, 12, 0, tzinfo=MOSCOW))
    assert exact.is_late is False

    late = _create(support.make_employee(), now=datetime(2026, 11, 30, 12, 0, 1, tzinfo=MOSCOW))
    assert late.is_late is True

    with pytest.raises(OrgError) as error:
        reports.create(author, week_start=date(2026, 11, 24), text="Не понедельник", now=NOW)
    assert error.value.code == "week_not_monday"


def test_late_flag_and_future_rejected():
    author, _head = _pair()
    late = _create(author, now=datetime(2026, 11, 30, 12, 0, 1, tzinfo=MOSCOW))
    assert late.is_late is True
    other = support.make_employee()
    support_org.make_member(other, author.memberships.get().unit)
    with pytest.raises(OrgError) as error:
        _create(other, week_start=date(2026, 12, 7), now=datetime(2026, 12, 7, 1, 0, tzinfo=MOSCOW))
    assert error.value.code == "week_not_finished"


def test_week_window_uses_operation_moment():
    author, _head = _pair()
    with pytest.raises(OrgError) as error:
        _create(author, now=datetime(2026, 11, 29, 23, 59, tzinfo=MOSCOW))
    assert error.value.code == "week_not_finished"
    report = _create(author, now=datetime(2026, 11, 30, 0, 0, tzinfo=MOSCOW))
    assert report.week_end_exclusive == date(2026, 11, 30)


def test_expired_week_rejected():
    author, _head = _pair()
    with pytest.raises(OrgError) as error:
        _create(author, week_start=date(2024, 10, 7), now=NOW)
    assert error.value.code == "week_expired"


def test_duplicate_week_rejected():
    author, _head = _pair()
    _create(author)
    with pytest.raises(OrgError) as error:
        _create(author, text="Повтор")
    assert error.value.code == "already_submitted"


def test_snapshot_fixed_on_edit():
    author, head = _pair()
    unit = author.memberships.get().unit
    report = _create(author)
    new_head = support.make_employee()
    support_org.make_member(new_head, unit, mark="head")
    reports.update(report, actor=author, version=1, text="Исправлено", plans="Новые планы", now=NOW)
    report.refresh_from_db()
    assert [row.user_id for row in report.recipients.all()] == [head.pk]


def test_stale_version_rejected_without_side_effects():
    author, head = _pair()
    report = _create(author)
    with pytest.raises(OrgError) as error:
        reports.update(report, actor=author, version=99, text="Чужая версия", now=NOW)
    assert error.value.code == "stale_version"
    report.refresh_from_db()
    assert report.text == "Сделано"
    assert report.version == 1
    with pytest.raises(OrgError) as error:
        reports.confirm(report, actor=head, version=99, rating="positive", now=NOW)
    assert error.value.code == "stale_version"


def test_audit_events_have_no_text(django_capture_on_commit_callbacks):
    author, head = _pair()
    captured = []

    def handler(**data):
        captured.append(data)

    events.subscribe("org.report_submitted", handler)
    events.subscribe("org.report_updated", handler)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            report = _create(author, text="СЕКРЕТНЫЙ ТЕКСТ ОТЧЁТА")
            reports.update(report, actor=author, version=1, text="НОВЫЙ СЕКРЕТ", now=NOW)
    finally:
        events.unsubscribe("org.report_submitted", handler)
        events.unsubscribe("org.report_updated", handler)
    from apps.core.models import AuditEvent

    for row in AuditEvent.objects.filter(object_type="work_report"):
        assert "СЕКРЕТ" not in json.dumps({"before": row.before, "after": row.after}, ensure_ascii=False)
    assert captured and all("text" not in data and "plans" not in data for data in captured)


def test_confirm_three_ratings():
    for rating in ("positive", "negative", "none"):
        author, head = _pair()
        report = _create(author)
        confirmed = reports.confirm(report, actor=head, version=1, rating=rating, comment="Комментарий", now=NOW)
        assert confirmed.state == "confirmed"
        assert confirmed.confirmer_id == head.pk
        assert confirmed.rating == rating
        assert confirmed.confirmed_at is not None


def test_second_confirm_rejected():
    author, head = _pair()
    report = _create(author)
    reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)
    with pytest.raises(OrgError) as error:
        reports.confirm(report, actor=head, version=2, rating="negative", now=NOW)
    assert error.value.code == "already_confirmed"


def test_admin_head_confirms_outsider_admin_does_not():
    tree = support_org.make_tree({"Отдел": {}})
    author = support.make_employee()
    support_org.make_member(author, tree["Отдел"])
    admin_head = support.make_admin()
    support_org.make_member(admin_head, tree["Отдел"], mark="head")
    report = _create(author)
    assert reports.can_confirm(admin_head, report) is True
    reports.confirm(report, actor=admin_head, version=1, rating="positive", now=NOW)

    author2, head2 = _pair()
    report2 = _create(author2)
    outsider = support.make_admin()
    assert reports.can_view(outsider, report2) is True
    assert reports.can_confirm(outsider, report2) is False
    with pytest.raises(OrgError) as error:
        reports.confirm(report2, actor=outsider, version=1, rating="positive", now=NOW)
    assert error.value.code == "not_recipient"


def test_reopen_clears_comment_and_version():
    author, head = _pair()
    report = _create(author)
    confirmed = reports.confirm(report, actor=head, version=1, rating="negative", comment="Секрет",
                                now=datetime(2026, 11, 30, 11, 0, tzinfo=MOSCOW))
    report.refresh_from_db()
    confirmed_at = report.confirmed_at
    reports.reopen(report, actor=head, version=2, now=NOW)
    report.refresh_from_db()
    assert report.state == "submitted"
    assert report.confirmer_id is None
    assert report.confirmed_at is None
    assert report.rating == "none"
    assert report.comment == ""
    assert report.version == 3
    from apps.core.models import AuditEvent

    opened = AuditEvent.objects.get(action="report.reopened")
    assert opened.before["confirmed_at"] == confirmed_at.isoformat()
    assert "Секрет" not in json.dumps(opened.before, ensure_ascii=False)
    with pytest.raises(OrgError) as error:
        reports.reopen(report, actor=head, version=3, now=NOW)
    assert error.value.code == "not_confirmed"


def test_recipient_state_change_blocks_access():
    author, head = _pair()
    report = _create(author)
    head.state = "invited"
    head.save(update_fields=["state"])
    assert reports.can_view(head, report) is False
    assert reports.can_confirm(head, report) is False
    assert not reports.visible_reports(head).filter(pk=report.pk).exists()
    with pytest.raises(OrgError) as error:
        reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)
    assert error.value.code == "not_recipient"

    author.state = "dismissed"
    author.save(update_fields=["state"])
    assert reports.can_view(author, report) is False
    assert not reports.visible_reports(author).filter(pk=report.pk).exists()


def test_audit_failure_rolls_back_transition(monkeypatch, django_capture_on_commit_callbacks):
    author, head = _pair()
    captured = []

    def handler(**data):
        captured.append(data)

    events.subscribe("org.report_submitted", handler)
    events.subscribe("org.report_confirmed", handler)
    try:
        def boom(*args, **kwargs):
            raise RuntimeError("audit down")

        with django_capture_on_commit_callbacks(execute=True):
            monkeypatch.setattr("apps.org.services.reports.audit.record", boom)
            with pytest.raises(RuntimeError):
                _create(author)
        from apps.org.models import WorkReport

        assert not WorkReport.objects.filter(author=author).exists()
        assert captured == []

        monkeypatch.undo()
        report = _create(author)
        with django_capture_on_commit_callbacks(execute=True):
            monkeypatch.setattr("apps.org.services.reports.audit.record", boom)
            with pytest.raises(RuntimeError):
                reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)
        report.refresh_from_db()
        assert report.state == "submitted"
        assert report.version == 1
        assert [data for data in captured if data.get("report_id") == report.pk and "rating" in data] == []
    finally:
        events.unsubscribe("org.report_submitted", handler)
        events.unsubscribe("org.report_confirmed", handler)


def test_comment_not_in_confirm_events_or_audit(django_capture_on_commit_callbacks):
    author, head = _pair()
    report = _create(author)
    captured = []

    def handler(**data):
        captured.append(data)

    events.subscribe("org.report_confirmed", handler)
    events.subscribe("org.report_reopened", handler)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            reports.confirm(report, actor=head, version=1, rating="positive",
                            comment="КОММЕНТАРИЙ-СЕКРЕТ", now=NOW)
            reports.reopen(report, actor=head, version=2, now=NOW)
    finally:
        events.unsubscribe("org.report_confirmed", handler)
        events.unsubscribe("org.report_reopened", handler)
    from apps.core.models import AuditEvent

    for row in AuditEvent.objects.filter(object_type="work_report"):
        assert "СЕКРЕТ" not in json.dumps({"before": row.before, "after": row.after}, ensure_ascii=False)
    assert captured and all("comment" not in data for data in captured)


def test_view_scope():
    author, head = _pair()
    report = _create(author)
    outsider = support.make_employee()
    assert reports.can_view(author, report) is True
    assert reports.can_view(head, report) is True
    assert reports.can_view(outsider, report) is False
    assert reports.visible_reports(head).filter(pk=report.pk).exists()
    assert not reports.visible_reports(outsider).filter(pk=report.pk).exists()
    admin = support.make_admin()
    assert reports.visible_reports(admin).filter(pk=report.pk).exists()