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


def test_live_object_targets_feed_and_task():
    """FR-1079: лента и задача зарегистрированы целями и разрешаются по правам."""
    from tests import support_feed, support_tasks

    user = support.make_employee()
    assert {"feed_post", "task"} <= set(favorites.targets())
    post = support_feed.make_post(user, to="all", text="Проверка избранного")
    task = support_tasks.make_task("Избранная задача", author=user, assignee=user)
    post_fav = favorites.add_object(user, target_key="feed_post", object_id=post.pk)
    task_fav = favorites.add_object(user, target_key="task", object_id=task.pk)
    assert post_fav.url == f"/feed/{post.pk}/" and "Проверка" in post_fav.title
    assert task_fav.url == f"/tasks/{task.pk}/" and "Избранная задача" in task_fav.title
    outsider = support.make_employee()
    with pytest.raises(favorites.FavoritesError):
        favorites.add_object(outsider, target_key="task", object_id=task.pk)


def test_favorites_page_actions_and_menu_item():
    user, other = support.make_employee(roles=[]), support.make_employee(roles=[])
    client = support.logged_in(user)
    assert client.get("/me/favorites/").status_code == 200
    html = client.get("/me/").content.decode()
    assert 'href="/me/favorites/"' in html and "data-favorite-add" in html
    response = client.post("/me/favorites/page/", {"favorite_path": "/tasks/", "favorite_title": "Задачи", "favorite_next": "/tasks/"})
    assert response.status_code == 302
    favorite = favorites.listing(user)[0]
    assert favorite["title"] == "Задачи" and favorite["url"] == "/tasks/"
    assert favorites.listing(other) == []
    page = client.get("/me/favorites/").content.decode()
    assert "Задачи" in page
    assert client.post(f"/me/favorites/{favorite['pk']}/remove/").status_code == 302
    assert favorites.listing(user) == []
    client.post("/me/favorites/page/", {"favorite_path": "/tasks/", "favorite_title": "Задачи"})
    assert client.post("/me/favorites/clear/").status_code == 302
    assert favorites.listing(user) == []