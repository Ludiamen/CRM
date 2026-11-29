import pytest
from django.utils import timezone

from apps.tasks.services import retention
from tests import support
from tests.support_tasks import make_task

pytestmark = pytest.mark.django_db


def test_old_task_without_parent():
    task = make_task()
    task.refresh_from_db()
    assert task.parent_id is None


def test_deleting_checklist_cascades_items():
    task = make_task()
    checklist_model = support.model("tasks.TaskChecklist")
    item_model = support.model("tasks.TaskChecklistItem")
    checklist = checklist_model.objects.create(task=task, title="Проверка")
    item = item_model.objects.create(checklist=checklist, title="Первый пункт")
    item_id = item.pk

    checklist.delete()

    assert not item_model.objects.filter(pk=item_id).exists()
    task.refresh_from_db()
    assert task.status == "new"


def test_purging_parent_keeps_child():
    now = timezone.now()
    parent = make_task(deleted_at=now - timezone.timedelta(days=365 * 10))
    child = make_task(parent=parent)
    checklist_model = support.model("tasks.TaskChecklist")
    item_model = support.model("tasks.TaskChecklistItem")
    checklist = checklist_model.objects.create(task=parent, title="Проверка")
    item = item_model.objects.create(checklist=checklist, title="Первый пункт")

    assert retention.purge(now)["tasks"] == 1

    child.refresh_from_db()
    assert child.parent_id is None
    assert not checklist_model.objects.filter(pk=checklist.pk).exists()
    assert not item_model.objects.filter(pk=item.pk).exists()
