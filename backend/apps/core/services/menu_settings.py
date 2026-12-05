"""Личная настройка левого меню (PLAN-027, FR-1083…FR-1086).

Хранится только скрытие и порядок уже доступных пунктов; права не меняются.
Новый пункт, которого нет в настройке, показывается в конце основного списка.
"""
from django.db import transaction

from apps.core.models import MenuSetting


def get(user) -> MenuSetting | None:
    return MenuSetting.objects.filter(user=user).first()


def _clean(values) -> list[str]:
    seen, result = set(), []
    for value in values or []:
        if not isinstance(value, str):
            continue
        item = value.strip()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def save(user, *, hidden, order) -> MenuSetting:
    """Сохраняет скрытие и порядок; пустые значения удаляют настройку."""
    hidden, order = _clean(hidden), _clean(order)
    with transaction.atomic():
        if not hidden and not order:
            MenuSetting.objects.filter(user=user).delete()
            return None
        setting, _ = MenuSetting.objects.update_or_create(user=user, defaults={"hidden": hidden, "order": order})
        return setting


def reset(user) -> None:
    MenuSetting.objects.filter(user=user).delete()


def apply(user, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Возвращает (видимые пункты в личном порядке, скрытые пункты в обычном порядке)."""
    setting = get(user)
    if setting is None:
        return list(items), []
    hidden = set(setting.hidden or [])
    order = [url for url in (setting.order or []) if url in {item["url"] for item in items}]
    index = {url: number for number, url in enumerate(order)}
    visible = [item for item in items if item["url"] not in hidden]
    visible.sort(key=lambda item: ((0, index[item["url"]]) if item["url"] in index
                                   else (1, item["order"], item["title"])))
    hidden_items = [item for item in items if item["url"] in hidden]
    return visible, hidden_items