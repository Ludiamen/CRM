"""T-33003: связи задач и диска с коллабой (FR-1194, FR-1195)."""
import pytest
from django.db import IntegrityError, models, transaction

from apps.collabs.services.collabs import create as create_collab
from apps.disk.models import Disk
from apps.groups.models import Group
from apps.tasks.models import Task
from tests import support

pytestmark = pytest.mark.django_db


def _owner():
    return support.make_employee(totp=False)


def test_task_collab_is_optional_set_null_with_index_and_scope_check():
    """FR-1194: `Task.collab` необязателен, SET_NULL, индекс по `(collab, status)`, группа и коллаба не вместе."""
    field = Task._meta.get_field("collab")
    assert field.null and field.remote_field.on_delete is models.SET_NULL
    assert {index.name for index in Task._meta.indexes} >= {"tasks_task_collab_status"}
    assert {constraint.name for constraint in Task._meta.constraints} >= {"tasks_task_scope_chk"}

    owner = _owner()
    collab = create_collab(owner, title="Задачная коллаба")
    group = Group.objects.create(title="Группа задач", owner=owner)
    with pytest.raises(IntegrityError), transaction.atomic():
        Task.objects.create(title="Две области", author=owner, assignee=owner, group=group, collab=collab)
    task = Task.objects.create(title="Коллаба", author=owner, assignee=owner, collab=collab)
    assert task.collab_id == collab.pk
    grouped = Task.objects.create(title="Группа", author=owner, assignee=owner, group=group)
    assert grouped.collab_id is None


def test_disk_collab_kind_constraints_and_unique_disk_per_collab():
    """FR-1195: `Disk.kind=collab`, `Disk.collab` только с пустыми owner/group, один диск на коллабу."""
    assert "collab" in Disk.Kind.values
    assert Disk._meta.get_field("collab").remote_field.on_delete is models.CASCADE
    assert {c.name for c in Disk._meta.constraints} >= {"disk_kind_owner", "disk_collab_uniq"}

    owner = _owner()
    collab = create_collab(owner, title="Дисковая коллаба")
    Disk.objects.filter(collab=collab).delete()  # диск создан службой; проверяем ограничения заново

    disk = Disk.objects.create(kind=Disk.Kind.COLLAB, collab=collab)
    assert (disk.owner_id, disk.group_id) == (None, None)
    with pytest.raises(IntegrityError), transaction.atomic():
        Disk.objects.create(kind=Disk.Kind.COLLAB, collab=collab)
    with pytest.raises(IntegrityError), transaction.atomic():
        Disk.objects.create(kind=Disk.Kind.COLLAB, collab=collab, owner=owner)
    group = Group.objects.create(title="Дисковая группа", owner=owner)
    with pytest.raises(IntegrityError), transaction.atomic():
        Disk.objects.create(kind=Disk.Kind.GROUP, group=group, collab=collab)
    with pytest.raises(IntegrityError), transaction.atomic():
        Disk.objects.create(kind=Disk.Kind.PERSONAL, owner=owner, collab=collab)