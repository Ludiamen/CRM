"""T-32004: страницы «Настройки → Чат-боты» и пункт меню (SPEC-032, FR-1180, FR-1181, FR-1184, FR-1185; NFR-854).

План 032: «Страницы и меню» → `/settings/bots/`, `/new/`, `/<id>/`, `token/`, `delete/`, `general/`;
право `bots.manage`; предупреждение о передаче текста и имени автора с обязательной отметкой;
токен показывается один раз. Вход — помощники `support_messenger` (`as_admin`, `make_user`,
`general`); разрешение имени подменяется (`socket.getaddrinfo`), сеть не зовётся. Токены берутся
из ответов и расшифрованной копии в базе, литералов нет; в сообщения об ошибках значения не идут.
"""
import re
import socket

import pytest

from tests import support
from tests import support_messenger as sm

pytestmark = pytest.mark.django_db

LIST_URL = "/settings/bots/"
NEW_URL = "/settings/bots/new/"
PUBLIC = "93.184.216.34"
HOOK = "https://bots.example.com/hook"
# текст предупреждения на форме создания (SPEC-032, сценарий 1; ADR-0032, п. 17)
WARNING = "текст адресованных боту сообщений и имя автора"


def _resolve(monkeypatch, addresses=(PUBLIC,)):
    """Подмена разрешения имени в службе ботов (как в test_bots_access.py)."""
    from apps.messenger.services import bots as bot_service

    def fake(host, port, *args, **kwargs):
        if isinstance(addresses, Exception):
            raise addresses
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (addr, port))
                for addr in addresses]

    monkeypatch.setattr(bot_service.socket, "getaddrinfo", fake)


def _create(monkeypatch, name="Приём заявок", url=HOOK, *, actor=None):
    """Бот службой от имени администратора; возвращает строку бота."""
    from apps.messenger.services import bots as bot_service

    _resolve(monkeypatch)
    actor = actor or sm.as_admin().user
    bot, _ = bot_service.create(name, url, actor, confirmed=True)
    return bot


def _shown_token(row) -> str:
    """Открытый токен бота из шифрованной копии (то, что видит администратор один раз)."""
    return support.fernet().decrypt(row.token_encrypted.encode()).decode()


def _events(action: str | None = None) -> list:
    Event = support.model("core.AuditEvent")
    found = Event.objects.filter(action__startswith="messenger.bot")
    if action is not None:
        found = found.filter(action=action)
    return list(found.order_by("id"))


def _spy_bot_service(monkeypatch) -> list[str]:
    """Оборачивает функции модуля `services.bots`: 403 не должен доходить до службы."""
    from apps.messenger.services import bots as bot_service
    import inspect

    calls: list[str] = []
    module_name = bot_service.__name__
    for name, value in vars(bot_service).items():
        if name.startswith("_") or not inspect.isfunction(value) or value.__module__ != module_name:
            continue

        def spy(*args, __name=name, __func=value, **kwargs):
            calls.append(__name)
            return __func(*args, **kwargs)

        monkeypatch.setattr(bot_service, name, spy)
    return calls


# --- NFR-854: право и меню --------------------------------------------------------------------------------------

def test_pages_forbidden_without_bots_manage(monkeypatch):
    """NFR-854 (SPEC-032, сценарий 1.1): без `bots.manage` — 403 на GET и POST всех шести адресов,
    служба ботов не вызывается, ботов и записей журнала нет; другие права настроек страницу не
    открывают."""
    calls = _spy_bot_service(monkeypatch)
    bot_id = 12345
    urls = [
        ("get", LIST_URL), ("get", NEW_URL), ("post", NEW_URL),
        ("get", f"{LIST_URL}{bot_id}/"), ("post", f"{LIST_URL}{bot_id}/"),
        ("post", f"{LIST_URL}{bot_id}/token/"), ("post", f"{LIST_URL}{bot_id}/delete/"),
        ("post", f"{LIST_URL}{bot_id}/general/"),
    ]
    clients = [
        sm.make_user().client,
        support.logged_in(support.make_with_permissions("settings.portal")),
        support.logged_in(support.make_with_permissions("settings.security", "feed.moderate")),
    ]
    for client in clients:
        for method, url in urls:
            response = getattr(client, method)(url, {"name": "Бот", "webhook_url": HOOK, "confirm": "1"})
            assert response.status_code == 403, f"{method.upper()} {url}: {response.status_code}"
    assert calls == [], f"403 обратился к службе ботов: {calls}"
    assert support.model("messenger.Bot").objects.count() == 0
    assert _events() == []


def test_menu_item_for_admin_and_not_for_employee():
    """FR-1180 (план 032, «Страницы и меню»): пункт «Чат-боты» — адрес `/settings/bots/`, значок
    настроек, `order` 67, виден по праву `bots.manage`; без права пункта нет."""
    from apps.core.services import permissions

    admin = sm.as_admin()
    by_url = {item["url"]: item for item in permissions.menu_for(admin.user)}
    assert "/settings/bots/" in by_url, "у администратора нет пункта «Чат-боты»"
    item = by_url["/settings/bots/"]
    assert (item["title"], item["icon"], item["order"]) == ("Чат-боты", "icons/gear.html", 67)

    employee = sm.make_user()
    assert "/settings/bots/" not in {entry["url"] for entry in permissions.menu_for(employee.user)}, \
        "пункт «Чат-боты» виден без bots.manage"


# --- FR-1180: список -------------------------------------------------------------------------------------------

def test_list_page_shows_bots_state_and_address(monkeypatch):
    """FR-1180 (SPEC-032, сценарий 1): список показывает ботов с именем, состоянием («активен» /
    «выключен») и адресом; зацепка страницы — `[data-messenger-page="bots"]`."""
    from apps.messenger.services import bots as bot_service

    admin = sm.as_admin()
    first = _create(monkeypatch, name="Приём заявок")
    second = _create(monkeypatch, name="Отчёты")
    bot_service.set_state(second, admin.user, False)

    response = admin.client.get(LIST_URL)
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert 'data-messenger-page="bots"' in html
    assert "Приём заявок" in html and "Отчёты" in html
    assert HOOK in html
    assert "активен" in html and "выключен" in html


# --- FR-1180, FR-1168: создание ---------------------------------------------------------------------------------

def test_new_form_warns_and_requires_confirmation(monkeypatch):
    """FR-1180 (SPEC-032, сценарии 1.2, 1.4): форма создания несёт предупреждение о передаче текста
    и имени автора во внешний сервис и отметку; без отметки бот не создаётся и форма просит
    подтверждение; плохой адрес — ошибка у поля «адрес»; с отметкой бот создаётся и токен показан
    ровно один раз — в ответе создания, а не в последующих страницах."""
    admin = sm.as_admin()
    Bot = support.model("messenger.Bot")

    page = admin.client.get(NEW_URL)
    assert page.status_code == 200
    html = page.content.decode("utf-8")
    assert WARNING in html, "нет предупреждения о передаче текста и имени автора"
    assert 'name="confirm"' in html

    _resolve(monkeypatch)
    unconfirmed = admin.client.post(NEW_URL, {"name": "Приём", "webhook_url": HOOK})
    assert unconfirmed.status_code == 200
    assert 'data-error="confirm"' in unconfirmed.content.decode("utf-8")
    assert Bot.objects.count() == 0

    bad = admin.client.post(NEW_URL, {"name": "Приём", "webhook_url": "http://bots.example.com/hook",
                                      "confirm": "1"})
    assert bad.status_code == 200
    assert 'data-error="webhook_url"' in bad.content.decode("utf-8")
    assert Bot.objects.count() == 0

    created = admin.client.post(NEW_URL, {"name": "Приём", "webhook_url": HOOK, "confirm": "1"})
    assert created.status_code == 200
    bot = Bot.objects.get(name="Приём")
    shown = _shown_token(bot)
    assert re.search(r"<code[^>]*data-bot-token[^>]*>", created.content.decode("utf-8")), \
        "токен не показан в ответе создания"
    assert shown in created.content.decode("utf-8")

    detail = admin.client.get(f"{LIST_URL}{bot.pk}/")
    assert detail.status_code == 200
    assert shown not in detail.content.decode("utf-8"), "токен показан повторно на странице бота"
    listing = admin.client.get(LIST_URL)
    assert shown not in listing.content.decode("utf-8"), "токен показан в списке"


# --- FR-1179: смена токена со страницы --------------------------------------------------------------------------

def test_token_rotation_shows_new_token_once(monkeypatch):
    """FR-1179, NFR-854: смена токена со страницы показывает новый токен один раз — в ответе POST;
    прежний токен в ответе отсутствует, повторное открытие страницы бота токенов не показывает."""
    admin = sm.as_admin()
    bot = _create(monkeypatch)
    first = _shown_token(bot)

    response = admin.client.post(f"{LIST_URL}{bot.pk}/token/")
    assert response.status_code == 200
    bot.refresh_from_db()
    second = _shown_token(bot)
    assert second != first
    html = response.content.decode("utf-8")
    assert second in html
    assert first not in html

    detail = admin.client.get(f"{LIST_URL}{bot.pk}/")
    assert second not in detail.content.decode("utf-8")
    assert first not in detail.content.decode("utf-8")


# --- FR-1168, FR-1180: страница бота ---------------------------------------------------------------------------

def test_detail_edit_and_state_toggle(monkeypatch):
    """FR-1168, FR-1180 (план 032, «Страницы и меню»): страница бота сохраняет имя и адрес (302 на
    ту же страницу) и переключает состояние кнопками включения/выключения; выключение стирает
    токен; повтор имени другого бота — ошибка у поля имени; журнал пишет `bot_updated`,
    `bot_disabled`, `bot_enabled`."""
    admin = sm.as_admin()
    bot = _create(monkeypatch, name="Старое имя")
    other = _create(monkeypatch, name="Чужое имя")

    saved = admin.client.post(f"{LIST_URL}{bot.pk}/", {"name": "Новое имя", "webhook_url": HOOK})
    assert saved.status_code == 302
    assert saved["Location"] == f"{LIST_URL}{bot.pk}/"
    bot.refresh_from_db()
    assert bot.name == "Новое имя"

    clash = admin.client.post(f"{LIST_URL}{bot.pk}/", {"name": "чужое имя", "webhook_url": HOOK})
    assert clash.status_code == 200
    assert 'data-error="name"' in clash.content.decode("utf-8")
    bot.refresh_from_db()
    assert bot.name == "Новое имя"

    disabled = admin.client.post(f"{LIST_URL}{bot.pk}/", {"action": "disable"})
    assert disabled.status_code == 302
    bot.refresh_from_db()
    assert (bot.state, bot.token_hash, bot.token_encrypted) == ("disabled", None, "")

    enabled = admin.client.post(f"{LIST_URL}{bot.pk}/", {"action": "enable"})
    assert enabled.status_code == 302
    bot.refresh_from_db()
    assert bot.state == "active"

    actions = [event.action for event in _events()]
    assert "messenger.bot_updated" in actions
    assert "messenger.bot_disabled" in actions
    assert "messenger.bot_enabled" in actions


def test_delete_two_steps_and_close_pages(monkeypatch):
    """FR-1184 (план 032, «Страницы и меню»): удаление — с подтверждением: POST без отметки
    возвращает второй шаг `[data-messenger-confirm]`, бот жив; с `confirm=1` — 302 в список, бот
    мягко удалён, страницы бота закрыты (404)."""
    admin = sm.as_admin()
    bot = _create(monkeypatch)

    first = admin.client.post(f"{LIST_URL}{bot.pk}/delete/")
    assert first.status_code == 200
    assert "data-messenger-confirm" in first.content.decode("utf-8")
    bot.refresh_from_db()
    assert bot.deleted_at is None

    second = admin.client.post(f"{LIST_URL}{bot.pk}/delete/", {"confirm": "1"})
    assert second.status_code == 302
    assert second["Location"] == LIST_URL
    bot.refresh_from_db()
    assert bot.deleted_at is not None

    assert admin.client.get(f"{LIST_URL}{bot.pk}/").status_code == 404
    assert admin.client.post(f"{LIST_URL}{bot.pk}/token/").status_code == 404
    assert admin.client.post(f"{LIST_URL}{bot.pk}/delete/", {"confirm": "1"}).status_code == 404
    assert admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "add"}).status_code == 404
    assert [event.action for event in _events("messenger.bot_deleted")] == ["messenger.bot_deleted"]


# --- FR-1181: общий чат ----------------------------------------------------------------------------------------

def test_general_chat_add_and_remove(monkeypatch):
    """FR-1181 (SPEC-032, сценарий 5.2): со страницы бота бот добавляется в «Общий чат» и
    убирается из него; строка `BotChat` появляется и исчезает; журнал пишет `bot.general_added` и
    `bot.general_removed` с номером чата."""
    admin = sm.as_admin()
    bot = _create(monkeypatch)
    chat = sm.general()

    added = admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "add"})
    assert added.status_code == 302
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 1

    again = admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "add"})
    assert again.status_code == 302
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 1

    removed = admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "remove"})
    assert removed.status_code == 302
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 0
    assert [event.after for event in _events("messenger.bot_general_added")] == [{"chat_id": chat.pk}]
    assert [event.after for event in _events("messenger.bot_general_removed")] == [{"chat_id": chat.pk}]


# --- NFR-854: чужой и несуществующий бот ------------------------------------------------------------------------

def test_missing_bot_pages_not_found(monkeypatch):
    """NFR-854: несуществующий бот — 404 на всех адресах с номером; подмена номера не открывает
    данные."""
    admin = sm.as_admin()
    missing = 987654
    assert admin.client.get(f"{LIST_URL}{missing}/").status_code == 404
    assert admin.client.post(f"{LIST_URL}{missing}/", {"name": "Бот"}).status_code == 404
    assert admin.client.post(f"{LIST_URL}{missing}/token/").status_code == 404
    assert admin.client.post(f"{LIST_URL}{missing}/delete/", {"confirm": "1"}).status_code == 404
    assert admin.client.post(f"{LIST_URL}{missing}/general/", {"action": "add"}).status_code == 404
    assert support.model("messenger.Bot").objects.count() == 0
