from datetime import date

import pytest
from django.urls import reverse

from apps.tasks.models import TaskTemplateRun
from apps.tasks.services import template_recurrence, template_runs, templates
from tests import support
from tests.support_tasks import make_task, staff_user

pytestmark = pytest.mark.django_db


def test_foreign_template_and_history_are_404():
    owner = staff_user()
    outsider = staff_user()
    template = templates.save_template(owner, title="Личный", assignee=owner)
    schedule = template_runs.save_schedule(owner, template.pk, rule=template_recurrence.Rule(
        start_date=date(2030, 1, 1), at=__import__("datetime").time(9), frequency="daily"))
    TaskTemplateRun.objects.create(schedule=schedule, scheduled_at=schedule.next_run_at, result="created")
    client = support.logged_in(outsider)

    for name in ("template", "template_schedule"):
        assert client.get(reverse(f"tasks:{name}", args=[template.pk])).status_code == 404
    assert client.post(reverse("tasks:template_delete", args=[template.pk])).status_code == 404
    assert client.get(reverse("tasks:templates")).status_code == 200
    assert "Личный" not in client.get(reverse("tasks:templates")).content.decode()


def test_result_link_uses_task_visibility():
    owner = staff_user()
    colleague = staff_user()
    template = templates.save_template(owner, title="Отчёт", assignee=owner)
    task = templates.create_task_from_template(owner, template.pk)
    schedule = template_runs.save_schedule(owner, template.pk, rule=template_recurrence.Rule(
        start_date=date(2030, 1, 1), at=__import__("datetime").time(9), frequency="daily"))
    TaskTemplateRun.objects.create(schedule=schedule, scheduled_at=schedule.next_run_at, result="created", task=task)
    page = support.logged_in(owner).get(reverse("tasks:template", args=[template.pk]))
    assert f'href="/tasks/{task.pk}/"' in page.content.decode()

    task.author = colleague
    task.assignee = colleague
    task.save()
    page = support.logged_in(owner).get(reverse("tasks:template", args=[template.pk]))
    html = page.content.decode()
    assert f'href="/tasks/{task.pk}/"' not in html
    assert "№%d" % task.pk not in html


def test_edit_and_create_preserve_validation():
    owner = staff_user()
    outsider = staff_user()
    template = templates.save_template(owner, title="Форма", assignee=owner)
    client = support.logged_in(owner)
    url = reverse("tasks:template", args=[template.pk])

    page = client.post(url, {"title": "", "assignee": owner.pk})
    assert page.status_code == 200
    assert 'data-error="title"' in page.content.decode()

    page = client.post(url, {"title": "Новое имя", "assignee": outsider.pk})
    assert page.status_code == 200
    template.refresh_from_db()
    assert template.title == "Форма"

    result = client.post(reverse("tasks:template_checklists", args=[template.pk]),
                         {"operation": "add_group", "title": "Проверка"})
    assert result.status_code == 302
    result = client.post(reverse("tasks:template_checklists", args=[template.pk]),
                         {"operation": "add_item", "group": "0", "title": "Пункт"})
    assert result.status_code == 302
    created = client.post(reverse("tasks:template_create", args=[template.pk]))
    task = support.model("tasks.Task").objects.get(author=owner)
    assert created.status_code == 302
    assert list(task.checklists.get().items.values_list("title", flat=True)) == ["Пункт"]


def test_save_from_task_reports_assignee_refusal():
    author = staff_user()
    collaborator = staff_user()
    task = make_task(author=author, assignee=collaborator)
    other = staff_user()
    task.assignee = other
    task.save()
    client = support.logged_in(author)
    page = client.post(reverse("tasks:template_from_task", args=[task.pk]))
    assert page.status_code == 200
    assert 'data-code="assignee_forbidden"' in page.content.decode()
    assert not templates.visible_templates(author).exists()


def test_schedule_reports_the_real_field():
    owner = staff_user()
    template = templates.save_template(owner, title="Расписание", assignee=owner)
    client = support.logged_in(owner)
    page = client.post(reverse("tasks:template_schedule", args=[template.pk]),
                       {"start_date": "01.02.2030", "at": "09:00", "frequency": "daily",
                        "interval": "не число"})
    assert page.status_code == 200
    assert 'data-error="interval"' in page.content.decode()
    page = client.post(reverse("tasks:template_schedule", args=[template.pk]),
                       {"start_date": "01.02.2030", "at": "25:00", "frequency": "daily"})
    assert 'data-error="at"' in page.content.decode()
    from django.utils import timezone
    assert f'value="{timezone.localdate():%d.%m.%Y}"' in client.get(
        reverse("tasks:template_schedule", args=[template.pk])).content.decode()
