"""Контекст шаблонов оболочки (T-240): название и логотип портала, меню по правам, подсказки сессии."""
from apps.core import extensions
from apps.core.services import permissions, portal_settings, sessions

HOME_ICON = "icons/home.html"


def _active(item_url: str, path: str) -> bool:
    if item_url == "/":
        return path == "/"
    return path.startswith(item_url)


def _top_bar(request) -> list[dict]:
    """Элементы верхней панели из точки `top_bar_items`: по `order`, при равенстве — порядок регистрации.

    Каждая функция точки и каждый `context` зовутся один раз за запрос. На страницах ошибок
    кнопка избранного не показывается: её поля содержали бы закрытый адрес.
    """
    items = []
    for func in extensions.registered("top_bar_items"):
        items.extend(func())
    if getattr(request, "_error_page", False):
        items = [item for item in items if item.key != "favorites"]
    items.sort(key=lambda item: item.order)  # сортировка устойчива: равные идут в порядке регистрации
    return [{"key": item.key, "template": item.template, "context": item.context(request)} for item in items]


def shell(request):
    """`portal` — название и логотип; `menu` — разделы, доступные по правам; `flashes` — разовые сообщения."""
    row = portal_settings.get()
    context = {
        "portal": {"name": row.name, "logo_url": row.logo.url if row.logo else ""},
        "flashes": [],
    }
    if hasattr(request, "session") and "flashes" in request.session:
        context["flashes"] = request.session.pop("flashes")
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and not sessions.is_limited(request):
        from apps.core.services import menu_settings
        described = permissions.menu_for(user, include_hidden=True)
        items = [
            {key: entry[key] for key in ("url", "title", "icon", "order", "badge", "live_badge") if key in entry}
            for entry in described]
        root = next((item for item in items if item["url"] == "/"), None)
        if root is None:
            items.insert(0, {"url": "/", "title": "Главная", "icon": HOME_ICON, "order": 0})
        else:
            items.remove(root)
            items.insert(0, root)
        visible, hidden = menu_settings.apply(user, items)
        context["top_bar"] = _top_bar(request)
        context["menu"] = [{**item, "active": _active(item["url"], request.path)} for item in visible]
        context["menu_hidden"] = [{**item, "active": _active(item["url"], request.path)} for item in hidden]
    return context
