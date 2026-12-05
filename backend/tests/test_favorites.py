"""Срез 027: служба личного избранного (PLAN-027, T-27007/T-27008; FR-1078…FR-1082)."""
import pytest

from apps.core import extensions
from apps.core.services import favorites
from tests import support

pytestmark = pytest.mark.django_db


def test_page_add_is_personal_and_idempotent():
    first, second = support.make_employee(), support.make_employee()
    one = favorites.add_page(first, path="/tasks/", title="Задачи")
    again = favorites.add_page(first, path="/tasks/", title="Другое имя")
    assert one.pk == again.pk and one.title == "Задачи"
    favorites.add_page(second, path="/tasks/", title="Задачи")
    assert [item["pk"] for item in favorites.listing(first)] == [one.pk]
    assert favorites.listing(first)[0]["url"] == "/tasks/"
    with pytest.raises(favorites.FavoritesError):
        favorites.add_page(first, path="tasks/", title="Без слэша")


def test_limit_and_clear(monkeypatch):
    monkeypatch.setattr(favorites, "LIMIT", 2)
    user = support.make_employee()
    favorites.add_page(user, path="/one/", title="Один")
    favorites.add_page(user, path="/two/", title="Два")
    with pytest.raises(favorites.FavoritesError):
        favorites.add_page(user, path="/three/", title="Три")
    assert favorites.clear(user) == 2
    assert favorites.listing(user) == []


def test_object_target_resolves_and_shows_unavailable():
    user = support.make_employee()

    def target_func():
        return [extensions.FavoriteTarget(key="demo", title="Демо", resolve=lambda who, pk: ("Демо 1", "/demo/1/")
                                          if pk == 1 else None)]
    with extensions.empty():
        extensions.register("favorite_targets", target_func)
        saved = favorites.add_object(user, target_key="demo", object_id=1)
        assert saved.target_key == "demo:1" and saved.title == "Демо 1"
        with pytest.raises(favorites.FavoritesError):
            favorites.add_object(user, target_key="demo", object_id=2)
        # объект исчез: запись остаётся, но показывается недоступной
        extensions.clear()
        extensions.register("favorite_targets", lambda: [extensions.FavoriteTarget(
            key="demo", title="Демо", resolve=lambda who, pk: None)])
        entry = favorites.listing(user)[0]
        assert entry["available"] is False and entry["title"] == "Недоступно" and entry["url"] == ""