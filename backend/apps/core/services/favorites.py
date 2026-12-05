"""Личное избранное (PLAN-027, FR-1078…FR-1082).

Запись принадлежит одному сотруднику; чужие записи не видны. Цели объектов
приходят точкой `favorite_targets`, поэтому ядро не импортирует задачи и ленту.
"""
from django.db import transaction

from apps.core import extensions
from apps.core.models import Favorite, User


class FavoritesError(ValueError):
    """Добавление отклонено; текст — для страницы."""


LIMIT = 200


def targets() -> dict:
    """Зарегистрированные цели избранного по ключу."""
    found = {}
    for func in extensions.registered("favorite_targets"):
        for target in func():
            found[target.key] = target
    return found


def _check_limit(user) -> None:
    if Favorite.objects.filter(user=user).count() >= LIMIT:
        raise FavoritesError(f"В избранном уже {LIMIT} записей. Уберите старые, чтобы добавить новую.")


def add_page(user, *, path: str, title: str) -> Favorite:
    """Добавляет страницу; повтор того же адреса возвращает прежнюю запись."""
    cleaned = (path or "").strip()
    if not cleaned.startswith("/"):
        raise FavoritesError("Страница не распознана.")
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        existing = Favorite.objects.filter(user=user, target_key=f"page:{cleaned}").first()
        if existing is not None:
            return existing
        _check_limit(user)
        return Favorite.objects.create(user=user, kind=Favorite.Kind.PAGE, target_key=f"page:{cleaned}",
                                       title=(title or cleaned).strip()[:255], url=cleaned)


def add_object(user, *, target_key: str, object_id: int) -> Favorite:
    """Добавляет объект зарегистрированной цели; без права или объекта — отказ."""
    target = targets().get(target_key)
    if target is None:
        raise FavoritesError("Такой объект в избранное не добавляется.")
    resolved = target.resolve(user, object_id)
    if resolved is None:
        raise FavoritesError("Объект недоступен.")
    title, url = resolved
    key = f"{target_key}:{object_id}"
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        existing = Favorite.objects.filter(user=user, target_key=key).first()
        if existing is not None:
            return existing
        _check_limit(user)
        return Favorite.objects.create(user=user, kind=Favorite.Kind.OBJECT, target_key=key, title=title[:255],
                                       url=url[:500])


def listing(user) -> list[dict]:
    """Избранное сотрудника: сначала страницы, затем объекты, внутри — новые выше.

    Объект, который больше не разрешается целью, показывается «недоступно» без содержимого.
    """
    by_key = targets()
    pages, objects = [], []
    for favorite in Favorite.objects.filter(user=user):
        entry = {"pk": favorite.pk, "title": favorite.title, "url": favorite.url,
                 "kind": favorite.kind, "available": True, "created_at": favorite.created_at}
        if favorite.kind == Favorite.Kind.OBJECT:
            key, _, raw_id = favorite.target_key.partition(":")
            target = by_key.get(key)
            resolved = target.resolve(user, int(raw_id)) if target and raw_id.isdigit() else None
            if resolved is None:
                entry.update(title="Недоступно", url="", available=False)
            else:
                entry["title"], entry["url"] = resolved[0][:255], resolved[1][:500]
            objects.append(entry)
        else:
            pages.append(entry)
    return pages + objects


def remove(user, pk: int) -> bool:
    deleted, _ = Favorite.objects.filter(user=user, pk=pk).delete()
    return bool(deleted)


def clear(user) -> int:
    deleted, _ = Favorite.objects.filter(user=user).delete()
    return deleted


def page_title(user, path: str) -> str:
    """Понятный заголовок страницы для избранного: раздел меню, затем особые пути."""
    from apps.core.services import permissions

    path = (path or "/").split("?")[0]
    best, best_len = None, -1
    for item in permissions.menu_for(user, include_hidden=True, with_badges=False):
        url = item["url"]
        if url != "/" and path.startswith(url) and len(url) > best_len:
            best, best_len = item["title"], len(url)
    if best:
        return best
    special = {"/": "Главная", "/me/": "Профиль", "/search/": "Поиск", "/me/favorites/": "Избранное",
               "/me/menu/": "Настройка меню"}
    if path in special:
        return special[path]
    return path.strip("/").replace("-", " ") or "Страница"
