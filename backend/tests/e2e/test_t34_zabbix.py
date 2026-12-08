"""Срез 034: заявки из Zabbix в браузере (SPEC-034; FR-1201…FR-1212, NFR-866…NFR-874).

Четыре сценария приёмки:
1. администратор открывает `/settings/zabbix/`, выпускает токен, выбирает очередь,
   вписывает разрешённый адрес и включает интеграцию; токен показан один раз;
2. PROBLEM уходит HTTP POST на `/api/zabbix/events/` и заводит заявку в выбранной
   очереди «Мониторинг»: заявитель и источник «Zabbix», хост/триггер/важность в карточке;
3. RESOLVED закрывает заявку решением «Восстановлено Zabbix»; повтор того же события
   даёт `duplicate` и не создаёт вторую заявку;
4. запрос без токена — 401 без заявки; страница настроек на 360 px без горизонтальной
   прокрутки.

Стенд — по образцу `test_t33_collabs.py`. Очередь заводится узлом структуры с отметкой
`servicedesk` и уникальным названием «Мониторинг-…» (стенд между тестами не сбрасывается).
Адрес клиента webhook задаётся заголовком `X-Forwarded-For` из сети TEST-NET-3; значение
токена в вывод проверок не попадает.
"""
import json
from uuid import uuid4

from playwright.sync_api import expect

from tests.e2e import helpers, helpers_messenger, helpers_org, helpers_sd

SETTINGS_URL = "/settings/zabbix/"
EVENTS_URL = "/api/zabbix/events/"
CLIENT_IP = "203.0.113.10"
RESOLUTION = "Восстановлено Zabbix"


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def _word() -> str:
    """Уникальное слово для поиска заявки (не из одних цифр — см. helpers_sd.ticket_number_by_subject)."""
    return f"zbx{uuid4().hex[:8]}"


def _monitoring_queue(page) -> str:
    """Отмечает очередью новый узел «Мониторинг-…»; возвращает имя для выбора в настройках."""
    name = _name("Мониторинг")
    unit_id = helpers_org.create_unit(page, name)
    helpers_sd.mark_queue(page, unit_id)
    return name


def _token_action(page) -> None:
    """Выпускает токен, если его ещё нет, иначе меняет: оба действия показывают значение один раз."""
    status = page.locator("[data-zabbix-token-status]").inner_text()
    action = "rotate" if "выпущен" in status and "не выпущен" not in status else "issue"
    page.locator(f'button[value="{action}"]').click()


def _configure(page) -> tuple[str, str]:
    """Настройка через страницу: токен, очередь, адрес и включение. Возвращает `(токен, имя очереди)`."""
    queue = _monitoring_queue(page)
    page.goto(SETTINGS_URL)
    expect(page.locator("[data-zabbix-page]")).to_be_visible()
    _token_action(page)
    token = page.locator("[data-zabbix-token]").inner_text().strip()
    assert token, "страница не показала выпущенный токен"
    form = page.locator("form[data-zabbix-form]")
    form.locator('select[name="queue"]').select_option(label=queue)
    form.locator('textarea[name="allowed_ips"]').fill(CLIENT_IP)
    form.locator('input[name="enabled"]').check()
    with page.expect_navigation():
        form.locator('button[value="save"]').click()
    expect(page.locator("[data-zabbix-token]")).to_have_count(0)
    expect(page.locator("[data-zabbix-token-status]")).to_contain_text("выпущен")
    return token, queue


def _event(word: str, *, event_id: str | None = None, status: str = "PROBLEM",
           severity: str = "High") -> dict:
    """Тело события Zabbix: только технические поля, без метрик и описания."""
    return {
        "event_id": event_id or f"evt-{uuid4().hex}",
        "status": status,
        "host": f"host-{word}",
        "trigger": f"Триггер {word}",
        "severity": severity,
        "occurred_at": "2026-12-08T12:00:00",
        "url": f"https://zabbix.example.invalid/tr_events.php?eventid={word}",
    }


def _post(page, portal_url: str, payload: dict, token: str | None):
    """HTTP POST webhook с разрешённого адреса; без токена — заголовка нет."""
    headers = {"Content-Type": "application/json", "X-Forwarded-For": CLIENT_IP}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return page.request.post(portal_url.rstrip("/") + EVENTS_URL, data=json.dumps(payload), headers=headers)


def test_t34_admin_configures_settings_page_and_token_is_shown_once(admin_page):
    """FR-1201, FR-1202, NFR-870: администратор выпускает токен, выбирает очередь, адрес и включает приём."""
    page = admin_page
    token, queue = _configure(page)
    assert token

    page.goto(SETTINGS_URL)
    expect(page.locator("[data-zabbix-form]")).to_be_visible()
    expect(page.locator('select[name="queue"] option:checked')).to_have_text(queue)
    expect(page.locator('textarea[name="allowed_ips"]')).to_have_value(CLIENT_IP + "/32")
    expect(page.locator('input[name="enabled"]')).to_be_checked()
    expect(page.locator("[data-zabbix-token]")).to_have_count(0)
    assert helpers.no_horizontal_scroll(page)


def test_t34_problem_creates_ticket_in_monitoring_queue(admin_page, portal_url):
    """FR-1203…FR-1206: PROBLEM принимается и заводит заявку в выбранной очереди с полями события."""
    page = admin_page
    token, queue = _configure(page)
    word = _word()
    response = _post(page, portal_url, _event(word), token)
    assert response.status == 200, f"webhook: {response.status}"
    body = response.json()
    assert body["result"] == "opened" and isinstance(body["ticket"], int)

    number = helpers_sd.ticket_number_by_subject(page, word)
    assert number == body["ticket"]
    card = helpers_sd.open_ticket(page, number)
    assert queue in helpers_sd.field_text(card, "queue")
    assert "Zabbix" in helpers_sd.field_text(card, "requester-name")
    assert "Zabbix" in helpers_sd.field_text(card, "source")
    assert "Высокая" in helpers_sd.field_text(card, "priority")
    assert word in card.inner_text()


def test_t34_resolved_closes_ticket_and_duplicate_does_not_open_second(admin_page, portal_url):
    """FR-1207…FR-1209: RESOLVED закрывает заявку решением «Восстановлено Zabbix», повтор — `duplicate`."""
    page = admin_page
    token, _queue = _configure(page)
    word = _word()
    problem = _event(word)
    first = _post(page, portal_url, problem, token)
    assert first.status == 200 and first.json()["result"] == "opened"
    number = first.json()["ticket"]

    resolved = _post(page, portal_url, {**problem, "status": "RESOLVED"}, token)
    assert resolved.status == 200, f"RESOLVED: {resolved.status}"
    assert resolved.json() == {"result": "closed", "ticket": number}
    card = helpers_sd.open_ticket(page, number)
    assert "Решена" in helpers_sd.field_text(card, "status")
    assert RESOLUTION in helpers_sd.field_text(card, "resolution")

    repeat = _post(page, portal_url, problem, token)
    assert repeat.status == 200 and repeat.json()["result"] == "duplicate"
    assert helpers_sd.tickets_by_subject(page, word) == [number], "повтор создал вторую заявку"


def test_t34_webhook_without_token_is_401_and_settings_page_is_360(admin_page, portal_url):
    """FR-1203, NFR-870: без токена — 401 без заявки; страница настроек не прокручивается на 360 px."""
    page = admin_page
    _configure(page)
    word = _word()
    response = _post(page, portal_url, _event(word), token=None)
    assert response.status == 401, f"без токена: {response.status}"
    assert response.json() == {"error": "unauthorized"}
    assert helpers_sd.tickets_by_subject(page, word) == []

    page.goto(SETTINGS_URL)
    expect(page.locator("[data-zabbix-form]")).to_be_visible()
    assert helpers_messenger.check_360(page), "страница настроек даёт горизонтальную прокрутку на 360 px"