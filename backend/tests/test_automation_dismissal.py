"""Увольнение автора правил автоматизации (PLAN-040, T-40001; FR-812, FR-1268…1270)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support
from tests.support_automation import make_action, make_rule, make_run

pytestmark = pytest.mark.django_db


def _pending_run(rule, *, event_id="created:1", subject_id=1):
    from apps.automation.models import RuleActionRun

    action = make_action(rule, 1, "comment", {"text": "позже"}, delay_seconds=3600)
    run = make_run(rule, subject_type="task", subject_id=subject_id, event_id=event_id)
    return RuleActionRun.objects.create(run=run, action=action, order=1, kind="comment", status="pending",
                                        due_at=timezone.now() + timedelta(hours=1))


def test_dismissal_disables_author_rules_and_cancels_pending(django_capture_on_commit_callbacks):
    from apps.automation.models import RuleActionRun
    from apps.core.models import AuditEvent
    from apps.org.services import people

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use")
    rule = make_rule(author, subject_type="task", scope="task_author", enabled=True)
    row = _pending_run(rule)
    with django_capture_on_commit_callbacks(execute=True):
        people.dismiss(author, actor=admin)
    rule.refresh_from_db()
    row.refresh_from_db()
    assert rule.enabled is False
    assert row.status == "skipped"
    assert row.reason == "правило выключено"
    event = AuditEvent.objects.filter(action="automation.rule_disabled", object_id=str(rule.pk)).latest("pk")
    assert event.actor_id is None


def test_disabled_and_foreign_rules_are_untouched(django_capture_on_commit_callbacks):
    from apps.automation.models import Rule
    from apps.core.models import AuditEvent
    from apps.org.services import people

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use")
    other = support.make_with_permissions("tasks.use")
    disabled = make_rule(author, subject_type="task", scope="task_author", enabled=False)
    foreign = make_rule(other, subject_type="task", scope="task_author", enabled=True)
    with django_capture_on_commit_callbacks(execute=True):
        people.dismiss(author, actor=admin)
    disabled.refresh_from_db()
    foreign.refresh_from_db()
    assert disabled.enabled is False
    assert foreign.enabled is True
    assert not AuditEvent.objects.filter(action="automation.rule_disabled", object_id=str(disabled.pk)).exists()
    assert Rule.objects.filter(pk=foreign.pk, enabled=True).exists()


def test_repeated_dismissal_event_is_idempotent():
    from apps.core.models import AuditEvent
    from apps.automation.services import rules

    author = support.make_with_permissions("tasks.use")
    rule = make_rule(author, subject_type="task", scope="task_author", enabled=True)
    assert rules.on_user_dismissed(user_id=author.pk) == 1
    assert rules.on_user_dismissed(user_id=author.pk) == 0
    assert AuditEvent.objects.filter(action="automation.rule_disabled", object_id=str(rule.pk)).count() == 1


def test_pending_of_previously_disabled_rule_is_skipped_by_tick():
    from apps.automation.models import RuleActionRun
    from apps.automation.services import tick

    from tests import support_tasks

    author = support.make_with_permissions("tasks.use")
    task = support_tasks.make_task(author=author, assignee=author)
    rule = make_rule(author, subject_type="task", scope="task_author", enabled=False)
    row = _pending_run(rule, subject_id=task.pk)
    tick.run_due(now=timezone.now() + timedelta(hours=2))
    row.refresh_from_db()
    assert row.status == "skipped"
    assert row.reason == "правило выключено"


def test_dismissal_audit_has_no_pii(django_capture_on_commit_callbacks):
    from apps.core.models import AuditEvent
    from apps.org.services import people

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use", email="author@example.invalid")
    make_rule(author, subject_type="task", scope="task_author", enabled=True)
    with django_capture_on_commit_callbacks(execute=True):
        people.dismiss(author, actor=admin)
    event = AuditEvent.objects.filter(action="automation.rule_disabled").latest("pk")
    assert "author@example.invalid" not in str(event.after)
    assert author.full_name not in str(event.after)