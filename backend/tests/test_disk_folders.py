"""Срез 031: папки, перемещение и корзина (T-31004, FR-1153, FR-1156)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def _disk(user=None):
    from apps.disk.services import storages

    return storages.personal_for(user or support.make_with_permissions("disk.use"))


def test_create_move_cycle_and_trash_restore():
    from apps.disk.services import folders

    user = support.make_with_permissions("disk.use")
    disk = _disk(user)
    parent = folders.create(user, disk, None, name="Родитель")
    child = folders.create(user, disk, parent, name="Ребёнок")
    with pytest.raises(folders.DiskError) as error:
        folders.move(user, parent, child)
    assert error.value.code == "cycle"
    folders.trash(user, child)
    child.refresh_from_db()
    assert folders.hidden(child)
    folders.restore(user, child)
    child.refresh_from_db()
    assert not folders.hidden(child)
    assert folders.breadcrumbs(child) == [parent, child]


def test_hidden_parent_hides_child():
    from apps.disk.services import folders

    user = support.make_with_permissions("disk.use")
    disk = _disk(user)
    parent = folders.create(user, disk, None, name="Скрытый")
    child = folders.create(user, disk, parent, name="Вложенный")
    folders.trash(user, parent)
    parent.refresh_from_db()
    child.refresh_from_db()
    assert folders.hidden(child)
    folders.restore(user, parent)
    parent.refresh_from_db()
    child.refresh_from_db()
    assert not folders.hidden(child)


def test_destroy_removes_subtree_rows():
    from apps.disk.models import DiskFolder
    from apps.disk.services import folders

    user = support.make_with_permissions("disk.use")
    disk = _disk(user)
    parent = folders.create(user, disk, None, name="Удаляемый")
    child = folders.create(user, disk, parent, name="Внутри")
    folders.trash(user, parent)
    stored = folders.destroy(user, parent)
    assert stored == set()
    assert not DiskFolder.objects.filter(pk__in=[parent.pk, child.pk]).exists()