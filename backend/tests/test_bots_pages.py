"""T-32004: страницы «Настройки → Чат-боты» и пункт меню (SPEC-032, FR-1180, FR-1181, FR-1184, FR-1185; NFR-854).

План 032: «Страницы и меню» → `/settings/bots/`, `/new/`, `/<id>/`, `token/`, `delete/`, `general/`;
право `bots.manage`; предупреждение о передаче текста и имени автора с обязательной отметкой;
токен показывается один раз. Вход — помощники `support_messenger` (`as_admin`, `make_user`,
`general`); разрешение имени подменяется (`socket.getaddrinfo`), сеть не зовётся. Токены берутся
из ответов и расшифрованной копии в базе, литералов нет; в сообщения об ошибках значения не идут.

Этап 2 (T-32007, T-32009): участие бота в чатах и страницы мессенджера — поиск «Написать»,
личный диалог `POST /messenger/chats/` с `bot=<id>`, добавление ботов в группу через
`POST /messenger/chats/<id>/members/`, название личного диалога, состав с ботами и блокировка
отправки выключенному боту. Боты этапа 2 — прямые строки `_row` без сети и токена.
"""

import re
import socket

import pytest
from django.utils import timezone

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


# ==================================================================================================================
# Этап 2 (T-32007, T-32009): участие бота в чатах, страницы «Написать» и беседы.
# Боты здесь — прямые строки без сети и токена (модель уже принята этапом 1).
# ==================================================================================================================


def _row(name="Робот Дежурный", *, state="active", deleted=False):
    """Строка бота прямой записью: сеть не зовётся, токен не создаётся."""
    from django.utils import timezone

    Bot = support.model("messenger.Bot")
    now = timezone.now()
    return Bot.objects.create(name=name, webhook_url=HOOK, state=state,
                              created_by=support.make_employee(), created_at=now, updated_at=now,
                              deleted_at=now if deleted else None)


def _in_chat(chat, bot, *, actor=None):
    """Строка `BotChat`: бот в чате; добавивший — переданный актор, иначе создатель чата или новый сотрудник."""
    from django.utils import timezone

    BotChat = support.model("messenger.BotChat")
    actor = actor or chat.created_by or support.make_employee()
    return BotChat.objects.create(bot=bot, chat=chat, added_by=actor, added_at=timezone.now())


# --- FR-1171: поиск «Написать» и личный диалог -------------------------------------------------------------------

def test_people_search_shows_active_bots_separately():
    """FR-1171 (сценарий 2): поиск «Написать» показывает активных ботов отдельной строкой с
    `data-bot-id` и пометкой «бот»; выключенный и удалённый не показываются."""
    viewer = sm.make_user(full_name="Ищущий Собеседника")
    active = _row("Робот Дежурный")
    _row("Робот Спящий", state="disabled")
    _row("Робот Удалённый", deleted=True)

    response = viewer.client.get("/messenger/people/", {"q": "Робот"})

    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert f'data-bot-id="{active.pk}"' in body, "нет строки активного бота с data-bot-id"
    assert "Робот Дежурный" in body and "бот" in body, "строка бота без имени или пометки"
    assert f"/messenger/?bot={active.pk}" in body, "у строки бота нет действия «Написать»"
    assert "Робот Спящий" not in body, "поиск показал выключенного бота"
    assert "Робот Удалённый" not in body, "поиск показал удалённого бота"

    empty = viewer.client.get("/messenger/people/", {"q": "Нет Такого"})
    assert empty.status_code == 200
    assert "data-bot-id" not in empty.content.decode("utf-8"), "поиск показал бота по чужому имени"


def test_write_page_with_bot_and_first_message_creates_dialog():
    """FR-1171: страница `?bot=<id>` не пишет в базу; первое сообщение создаёт личный диалог
    `pair_key = "u<id>:b<id>"` со строкой `ChatMember` сотрудника и `BotChat` бота; повторная
    отправка даёт тот же чат."""
    Chat, ChatMember = support.model("messenger.Chat"), support.model("messenger.ChatMember")
    viewer = sm.make_user(full_name="Пишущий Боту")
    bot = _row()

    page = viewer.client.get("/messenger/", {"bot": bot.pk})
    assert page.status_code == 200, f"страница ?bot=: {page.status_code}"
    body = page.content.decode("utf-8")
    assert "Робот Дежурный" in body, "на странице нет имени бота-адресата"
    assert "Кому" in body, "на странице нет строки адресата"
    assert f'name="bot" value="{bot.pk}"' in body, "форма не несёт скрытое поле бота"
    assert not Chat.objects.filter(kind="personal").exists(), "страница ?bot= создала пустой чат"

    sent = viewer.client.post("/messenger/chats/", {"kind": "personal", "bot": bot.pk, "text": "Привет"})
    assert sent.status_code == 302, f"создание диалога с ботом: {sent.status_code}"
    chat = Chat.objects.get(kind="personal")
    assert chat.pair_key == f"u{viewer.user.pk}:b{bot.pk}", f"pair_key: {chat.pair_key!r}"
    assert chat.title == ""
    assert list(ChatMember.objects.filter(chat=chat).values_list("user_id", flat=True)) == [viewer.user.pk]
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 1
    assert support.model("messenger.Message").objects.filter(chat=chat).count() == 1

    again = viewer.client.post("/messenger/chats/", {"kind": "personal", "bot": bot.pk, "text": "Ещё"})
    assert again.status_code == 302
    assert again["Location"] == sent["Location"], "второй диалог с тем же ботом"
    assert Chat.objects.filter(kind="personal").count() == 1


def test_create_bot_dialog_missing_or_unavailable_bot():
    """FR-1171, NFR-854: несуществующий, выключенный и удалённый бот — 404, чат не создаётся;
    страница `?bot=` без бота открывается без адресата."""
    Chat = support.model("messenger.Chat")
    viewer = sm.make_user(full_name="Пишущий Несуществующему")
    Bot = support.model("messenger.Bot")
    sleeping = _row("Робот Спящий", state="disabled")
    gone = _row("Робот Удалённый", deleted=True)

    for bad in (987654, sleeping.pk, gone.pk):
        answer = viewer.client.post("/messenger/chats/", {"kind": "personal", "bot": bad, "text": "Привет"})
        assert answer.status_code == 404, f"бот {bad}: {answer.status_code}"

    missing = viewer.client.get("/messenger/", {"bot": 987654})
    assert missing.status_code == 200
    assert "Кому" not in missing.content.decode("utf-8"), "страница ?bot= показала адресата"
    assert not Chat.objects.filter(kind="personal").exists()
    assert Bot.objects.filter(pk__in=[sleeping.pk, gone.pk]).count() == 2


def test_personal_bot_chat_title_and_blocked_send():
    """FR-1171, FR-1184 (сценарии 2.2, 6.2): название беседы с ботом — имя бота; сообщения бота
    видны с именем и пометкой «бот» без ссылки на карточку; выключенному и удалённому боту
    отправка блокируется — поле ввода скрыто, POST даёт 403, история читается."""
    from apps.messenger.services import chats, messages

    viewer = sm.make_user(full_name="Собеседник Бота")
    bot = _row()
    chat = chats.personal_bot(viewer.user, bot)
    messages.send(chat, viewer.user, "Вопрос боту")
    messages.send_as_bot(chat, bot, "Ответ бота")
    Bot = support.model("messenger.Bot")

    page = viewer.client.get(f"/messenger/chats/{chat.pk}/")
    assert page.status_code == 200
    body = page.content.decode("utf-8")
    assert "Робот Дежурный" in body, "название беседы — не имя бота"
    assert "Робот Дежурный (бот)" in body, "сообщение бота без имени и пометки"
    assert 'data-own="0"' in body, "сообщение бота помечено своим"
    assert "/staff/" not in body, "сообщение бота дало ссылку на карточку"
    assert "Вопрос боту" in body and "Ответ бота" in body

    Bot.objects.filter(pk=bot.pk).update(state="disabled")
    bot.refresh_from_db()
    blocked = viewer.client.get(f"/messenger/chats/{chat.pk}/")
    assert blocked.status_code == 200, "выключенный бот закрыл историю"
    blocked_body = blocked.content.decode("utf-8")
    assert "Ответ бота" in blocked_body, "история с выключенным ботом не читается"
    assert "data-messenger-send-blocked" in blocked_body, "нет пометки заблокированной отправки"
    assert 'id="messenger-form"' not in blocked_body, "поле ввода доступно выключенному боту"
    refused = viewer.client.post(f"/messenger/chats/{chat.pk}/messages/", {"text": "Ещё вопрос"})
    assert refused.status_code == 403, f"отправка выключенному боту: {refused.status_code}"

    Bot.objects.filter(pk=bot.pk).update(state="active", deleted_at=timezone.now())
    gone = viewer.client.get(f"/messenger/chats/{chat.pk}/")
    assert gone.status_code == 200, "удалённый бот закрыл историю"
    assert "data-messenger-send-blocked" in gone.content.decode("utf-8")


# --- FR-1181: боты в групповом и общем чате ----------------------------------------------------------------------

def test_group_members_endpoint_adds_and_removes_bots():
    """FR-1181 (сценарий 5): создатель добавляет бота в групповой чат через `POST …/members/`
    (`bots[]`), повторное добавление идемпотентно, не создатель — 403, выключенный бот — ошибка
    у поля; удаление (`remove_bots[]`) снимает строку `BotChat`, история остаётся."""
    BotChat = support.model("messenger.BotChat")
    creator = sm.make_user(full_name="Создатель Группы")
    member = sm.make_user(full_name="Участник Группы")
    chat = sm.group(creator, [member], title="Группа с ботом")
    bot = _row()
    sleeping = _row("Робот Сонный", state="disabled")

    added = creator.client.post(f"/messenger/chats/{chat.pk}/members/", {"bots": [bot.pk]})
    assert added.status_code == 302, f"добавление бота: {added.status_code}"
    assert BotChat.objects.filter(chat=chat).count() == 1

    again = creator.client.post(f"/messenger/chats/{chat.pk}/members/", {"bots": [bot.pk]})
    assert again.status_code == 302
    assert BotChat.objects.filter(chat=chat).count() == 1, "повторное добавление создало вторую строку"

    denied = member.client.post(f"/messenger/chats/{chat.pk}/members/", {"bots": [bot.pk]})
    assert denied.status_code == 403, f"не создатель добавил бота: {denied.status_code}"

    bad = creator.client.post(f"/messenger/chats/{chat.pk}/members/", {"bots": [sleeping.pk]})
    assert bad.status_code == 200, f"выключенный бот: {bad.status_code}"
    bad_body = bad.content.decode("utf-8")
    assert 'data-error="bots"' in bad_body and 'data-code="bot_missing"' in bad_body, (
        "нет отказа у поля bots для выключенного бота")
    assert BotChat.objects.filter(chat=chat).count() == 1, "выключенный бот добавлен"

    from apps.messenger.services import messages

    messages.send_as_bot(chat, bot, "Сообщение бота в группе")
    removed = creator.client.post(f"/messenger/chats/{chat.pk}/members/", {"remove_bots": [bot.pk]})
    assert removed.status_code == 302
    assert BotChat.objects.filter(chat=chat).count() == 0, "строка бота не снята"
    assert support.model("messenger.Message").objects.filter(chat=chat, bot=bot).count() == 1, (
        "удаление бота из чата стёрло историю")


def test_group_and_general_composition_show_bots():
    """FR-1181, FR-1170: состав группового и «Общего чата» показывает бота отдельной строкой с
    пометкой «(бот)»; удалённый бот из состава пропадает."""
    creator = sm.make_user(full_name="Создатель Состава")
    member = sm.make_user(full_name="Участник Состава")
    group_chat = sm.group(creator, [member], title="Группа состава")
    general_chat = sm.general()
    bot = _row("Робот Составный")
    _in_chat(group_chat, bot)
    _in_chat(general_chat, bot)

    group_page = creator.client.get(f"/messenger/chats/{group_chat.pk}/")
    assert group_page.status_code == 200
    group_body = group_page.content.decode("utf-8")
    assert "Робот Составный (бот)" in group_body, "в составе группы нет бота"
    assert "Создатель Состава" in group_body, "в составе группы нет сотрудников"

    general_page = member.client.get(f"/messenger/chats/{general_chat.pk}/")
    assert general_page.status_code == 200
    assert "Робот Составный (бот)" in general_page.content.decode("utf-8"), "в составе общего чата нет бота"

    support.model("messenger.Bot").objects.filter(pk=bot.pk).update(deleted_at=timezone.now())
    after = creator.client.get(f"/messenger/chats/{group_chat.pk}/")
    assert after.status_code == 200
    assert "Робот Составный" not in after.content.decode("utf-8"), "удалённый бот остался в составе"


def test_personal_bot_dialog_in_chat_list():
    """FR-1169, FR-1171: личный диалог с ботом виден в списке чатов с именем бота в названии и
    превью сообщения бота."""
    from apps.messenger.services import chats, messages

    viewer = sm.make_user(full_name="Смотрящий Список")
    bot = _row("Робот Из Списка")
    personal = chats.personal_bot(viewer.user, bot)
    messages.send_as_bot(personal, bot, "Сообщение в личный диалог")

    page = viewer.client.get("/messenger/")
    assert page.status_code == 200
    body = page.content.decode("utf-8")
    assert "Робот Из Списка" in body, "в списке чатов нет названия диалога с ботом"
    assert f"/messenger/chats/{personal.pk}/" in body, "в списке нет ссылки на диалог с ботом"
    assert "Сообщение в личный диалог" in body, "в списке нет превью сообщения бота"


def test_group_creator_has_bots_panel_to_add_and_remove():
    """FR-1181: создатель группового чата видит блок «Боты чата», может добавить активного бота
    формой `bots` и убрать его `remove_bots`; участник без роли создателя блока не видит."""
    creator = sm.make_user(full_name="Создатель Ботов")
    member = sm.make_user(full_name="Участник Ботов")
    chat = sm.group(creator, [member], title="Группа ботов")
    available = _row("Робот Доступный")

    page = creator.client.get(f"/messenger/chats/{chat.pk}/")
    assert page.status_code == 200
    body = page.content.decode("utf-8")
    assert 'data-messenger-chat-bots' in body, "у создателя нет блока ботов"
    assert f'<option value="{available.pk}">Робот Доступный (бот)</option>' in body

    added = creator.client.post(f"/messenger/chats/{chat.pk}/members/", {"bots": [available.pk]})
    assert added.status_code == 302
    assert support.model("messenger.BotChat").objects.filter(chat=chat, bot=available).exists()

    after = creator.client.get(f"/messenger/chats/{chat.pk}/")
    after_body = after.content.decode("utf-8")
    assert f'data-bot-member="{available.pk}"' in after_body
    assert f'<option value="{available.pk}">' not in after_body, "добавленный бот остался в списке доступных"

    member_page = member.client.get(f"/messenger/chats/{chat.pk}/")
    assert 'data-messenger-chat-bots' not in member_page.content.decode("utf-8"), \
        "участник без роли создателя видит управление ботами"


def test_bots_page_query_count_does_not_grow_with_bots(monkeypatch):
    """NFR-851: страница `/settings/bots/` отдаёт данные постоянным числом запросов к
    `messenger_bot` — от 1 до 12 ботов; команды и доставки вычитываются пакетно."""
    from django.utils import timezone
    from apps.messenger.models import BotCommand, BotDelivery
    from apps.messenger.services import messages

    admin = sm.as_admin()
    first = _row("Робот Счёта 01")
    now = timezone.now()
    chat = sm.general()
    message = messages.send_as_bot(chat, first, "Доставка для счёта")
    for index in range(2, 13):
        bot = _row(f"Робот Счёта {index:02d}")
        BotCommand.objects.create(bot=bot, name=f"cmd{index}", created_at=now)
        BotDelivery.objects.create(bot=bot, chat=chat, message=message,
                                   trigger=BotDelivery.Trigger.PRIVATE, state=BotDelivery.State.SENT,
                                   attempts=1, log=[], reason="", created_at=now)
    BotCommand.objects.create(bot=first, name="first", created_at=now)

    admin.client.get(LIST_URL)  # прогрев сессии и прав
    with sm.capture_sql() as one:
        assert admin.client.get(LIST_URL).status_code == 200

    extra = [_row(f"Ещё робот {index:02d}") for index in range(13, 23)]
    for index, bot in enumerate(extra):
        BotCommand.objects.create(bot=bot, name=f"more{index}", created_at=now)
    with sm.capture_sql() as many:
        assert admin.client.get(LIST_URL).status_code == 200

    bot_queries = [sql for sql in many if '"messenger_bot"' in sql]
    one_bot_queries = [sql for sql in one if '"messenger_bot"' in sql]
    assert len(bot_queries) == len(one_bot_queries), (
        f"запросы к messenger_bot растут с числом ботов: {len(one_bot_queries)} → {len(bot_queries)}")
    assert len(bot_queries) <= 4, f"страница ботов делает {len(bot_queries)} запросов к messenger_bot"


def test_deleted_bot_keeps_dialog_title_and_hides_file_upload():
    """FR-1171, FR-1184: имя удалённого бота остаётся названием личного диалога; в диалоге с ботом
    нет кнопки прикрепления файла (файлы боту вне среза)."""
    from apps.messenger.services import chats

    viewer = sm.make_user(full_name="Смотрящий Удаление")
    bot = _row("Робот Удаляемый", deleted=True)
    personal = chats.personal_bot(viewer.user, bot)

    page = viewer.client.get(f"/messenger/chats/{personal.pk}/")
    assert page.status_code == 200
    body = page.content.decode("utf-8")
    assert "Робот Удаляемый" in body, "удалённый бот потерял имя в заголовке диалога"
    assert "Прикрепить файл" not in body, "в диалоге с ботом осталась отправка файла"
    assert "data-messenger-send-blocked" in body, "удалённому боту не заблокирована отправка"
