"""Срез 032: чат-боты в браузере (SPEC-032, FR-1168…FR-1181, NFR-854, NFR-855).

Четыре сценария приёмки:
1. администратор создаёт бота: предупреждение и обязательная отметка, токен показан один раз;
2. личный диалог: сотрудник пишет боту, ответ бота приходит через API портала с Bearer-токеном;
3. групповой чат: создатель добавляет бота блоком «Боты чата», в тексте — упоминание `@[b<id>]`
   и команда (доставку на вебхук в браузере не проверяем: внешней службы нет);
4. 360 px: страница `/settings/bots/` и личный диалог без горизонтальной прокрутки.

Стенд — по образцу `test_t31_disk_documents.py`: учётки заводятся фикстурой `employee`, администратор —
`admin_page`, отдельные контексты — `new_context`. Вебхук указывается публичным адресом без DNS
(`https://93.184.216.34/hook`): проверка SSRF при сохранении имя не разрешает, сеть не зовётся.
Токен в сообщения и вывод не попадает — только в заголовок `Authorization`.
"""
import re
from uuid import uuid4

from playwright.sync_api import FormData, expect

from tests.e2e import helpers, helpers_messenger, helpers_org

WARNING = "текст адресованных боту сообщений и имя автора"
WEBHOOK = "https://93.184.216.34/hook"
CHAT_URL = re.compile(r"/messenger/chats/(\d+)/")
BOT_FORM = re.compile(r"/settings/bots/(\d+)/")


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def _create_bot(admin_page, prefix: str) -> tuple[int, str]:
    """Создаёт бота формой `/settings/bots/new/`; возвращает `(номер, токен)`.

    Сначала отправка без отметки — отказ у поля `confirm`; затем с отметкой — страница бота с токеном.
    Токен читается из `[data-bot-token]` и повторно на страницах не показывается.
    """
    name = _name(prefix)
    admin_page.goto("/settings/bots/new/")
    expect(admin_page.get_by_text(WARNING, exact=False)).to_be_visible()
    form = admin_page.locator('form[action="/settings/bots/new/"]')
    form.locator('input[name="name"]').fill(name)
    form.locator('input[name="webhook_url"]').fill(WEBHOOK)

    form.get_by_role("button", name="Создать").click()
    expect(admin_page.locator('[data-error="confirm"]')).to_be_visible()
    expect(admin_page).to_have_url(re.compile(r"/settings/bots/new/$"))

    form.locator('input[name="confirm"]').check()
    form.get_by_role("button", name="Создать").click()
    token_node = admin_page.locator("[data-bot-token]")
    expect(token_node).to_be_visible()
    token = token_node.inner_text().strip()
    assert len(token) >= 32, "токен короче 32 знаков"
    action = admin_page.locator('form[action^="/settings/bots/"]').first.get_attribute("action")
    found = BOT_FORM.fullmatch(action or "")
    assert found, f"форма страницы бота имеет адрес {action!r}"
    bot_id = int(found.group(1))

    admin_page.goto(f"/settings/bots/{bot_id}/")
    expect(admin_page.locator("[data-bot-token]")).to_have_count(0)
    admin_page.goto("/settings/bots/")
    expect(admin_page.locator("[data-bot-token]")).to_have_count(0)
    return bot_id, token


def _open_bot_dialog(page, bot_id: int, text: str) -> int:
    """Личный диалог из `/messenger/?bot=<id>`: первое сообщение и переход в беседу; возвращает номер чата."""
    page.goto(f"/messenger/?bot={bot_id}")
    expect(page.locator('[data-messenger-page="write"]')).to_be_visible()
    form = page.locator("#messenger-form")
    form.locator('textarea[name="text"]').fill(text)
    form.get_by_role("button", name="Отправить").click()
    page.wait_for_url(CHAT_URL)
    return int(CHAT_URL.search(page.url).group(1))


def _api(page, path: str, token: str, payload: dict):
    """Запрос API бота с Bearer-токеном (CSRF для этих адресов отключён)."""
    return page.request.post(path, data=payload, headers={"Authorization": f"Bearer {token}"})


def _bot_author(page, bot_id: int):
    return page.locator(f'[data-message-id] [data-bot-author="{bot_id}"]')


def test_t32_admin_creates_bot_and_sees_token_once(admin_page):
    """FR-1168, FR-1180, FR-1179: форма с предупреждением и отметкой; токен показан один раз."""
    bot_id, token = _create_bot(admin_page, "Приём")
    assert bot_id > 0 and token

    admin_page.goto("/settings/bots/")
    expect(admin_page.locator('[data-messenger-page="bots"]')).to_be_visible()
    expect(admin_page.locator("[data-bots-list]")).to_contain_text("Приём")
    expect(admin_page.locator("[data-bots-list]")).to_contain_text(WEBHOOK)
    expect(admin_page.locator("[data-bots-list]")).to_contain_text("активен")


def test_t32_personal_dialog_and_api_reply(admin_page, employee):
    """FR-1171, FR-1177, FR-1182: сотрудник пишет боту; ответ приходит через API и виден с пометкой «бот»."""
    bot_id, token = _create_bot(admin_page, "Личный")
    account = employee(full_name=f"Диалог Тест {uuid4().hex[:6]}")
    page = account.page

    text = _name("Вопрос")
    chat_id = _open_bot_dialog(page, bot_id, text)
    expect(page.locator("#messenger-messages")).to_contain_text(text)

    reply = _name("Ответ")
    response = _api(page, "/api/bots/messages/", token, {"chat_id": chat_id, "text": reply})
    assert response.status == 200, f"API бота: {response.status} {response.text()}"
    assert response.json().get("id"), "API не вернул номер сообщения"

    page.reload()
    expect(page.locator("#messenger-messages")).to_contain_text(reply, timeout=20_000)
    expect(_bot_author(page, bot_id)).to_contain_text("(бот)")


def test_t32_group_adds_bot_and_keeps_mention_and_command(admin_page, employee):
    """FR-1181, FR-1172, FR-1173: создатель добавляет бота в группу; упоминание и команда — в тексте."""
    bot_id, token = _create_bot(admin_page, "Групповой")
    creator = employee(full_name=f"Создатель Бота {uuid4().hex[:6]}")
    member = employee(full_name=f"Участник Бота {uuid4().hex[:6]}")
    page = creator.page

    data = FormData()
    data.set("kind", "group")
    data.set("title", _name("Группа ботов"))
    data.append("members", member.id)
    created = helpers_org.direct_post(page, "/messenger/chats/", data)
    assert created.status == 302, f"создание группы: {created.status}"
    chat_id = int(CHAT_URL.search(created.headers.get("location", "")).group(1))

    page.goto(f"/messenger/chats/{chat_id}/")
    expect(page.locator("[data-messenger-chat-bots]")).to_be_visible()
    page.locator("[data-messenger-chat-bots] select[name=bots]").select_option(str(bot_id))
    page.get_by_role("button", name="Добавить бота").click()
    expect(page.locator(f'[data-bot-member="{bot_id}"]')).to_contain_text("(бот)")

    registered = _api(page, "/api/bots/commands/", token, {"name": "help"})
    assert registered.status == 200, f"регистрация команды: {registered.status} {registered.text()}"
    assert registered.json().get("name") == "help"

    helpers_messenger.write(page, f"@[b{bot_id}] /help")
    expect(page.locator(f'[data-mention="b{bot_id}"]')).to_be_visible()
    expect(page.locator("#messenger-messages")).to_contain_text("/help")


def test_t32_bots_page_and_dialog_360(admin_page, employee):
    """FR-1147 (по аналогии с диском), FR-1180: `/settings/bots/` и личный диалог без прокрутки на 360 px."""
    bot_id, _token = _create_bot(admin_page, "Мобильный")
    account = employee(full_name=f"Мобильный Бот {uuid4().hex[:6]}")
    page = account.page
    chat_id = _open_bot_dialog(page, bot_id, _name("Мобильный вопрос"))

    admin_page.set_viewport_size({"width": 360, "height": 800})
    admin_page.goto("/settings/bots/")
    expect(admin_page.locator('[data-messenger-page="bots"]')).to_be_visible()
    assert helpers.no_horizontal_scroll(admin_page), "страница ботов даёт горизонтальную прокрутку на 360 px"

    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(f"/messenger/chats/{chat_id}/")
    expect(page.locator('[data-messenger-page="chat"]')).to_be_visible()
    assert helpers.no_horizontal_scroll(page), "личный диалог даёт горизонтальную прокрутку на 360 px"