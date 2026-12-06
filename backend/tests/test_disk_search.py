"""Срез 031: поиск по диску (T-31011, FR-1158, NFR-844)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_search_finds_own_folder_and_hides_stranger():
    from apps.core.extensions import ParsedQuery
    from apps.disk.services import folders, search, storages

    owner = support.make_with_permissions("disk.use")
    stranger = support.make_with_permissions("disk.use")
    disk = storages.personal_for(owner)
    folders.create(owner, disk, None, name="Договор 031", description="акт передачи")
    provider = search.search_providers()[0]
    rows = provider.search(owner, ParsedQuery(words=["Договор"], text="Договор", raw="Договор"), 20, 0)
    assert any("Договор 031" == row.title for row in rows)
    assert provider.search(stranger, ParsedQuery(words=["Договор"], text="Договор", raw="Договор"), 20, 0) == []
    total, more = provider.count(owner, ParsedQuery(words=["акт"], text="акт", raw="акт"))
    assert total == 1 and more is False


def test_search_available_needs_disk_use():
    from apps.disk.services import search

    assert search.available(support.make_with_permissions("disk.use")) is True
    assert search.available(support.make_with_permissions("staff.view")) is False