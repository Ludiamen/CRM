"""T-34011: страница «Настройки портала → Настройки Zabbix» и пункт меню (SPEC-034; FR-1201, FR-1202, NFR-870).

Проверяется: без права `settings.portal` — 403 на GET и на все действия POST, служба не меняет
строку; страница показывает только отмеченные очереди, сохранение включённости, очереди и адресов
с канонизацией; включение без токена и с пустым списком адресов даёт ошибку формы; токен
показывается один раз при выпуске и смене и не повторяется при перезагрузке; отзыв стирает хэш;
пункт «Настройки Zabbix» (`settings.portal`, order 69) есть у администратора и нет без права.
"""
import pytest

from apps.core.services import crypto
from apps.integrations.zabbix.models import ZabbixSettings
from apps.integrations.zabbix.services import settings as service
from tests import support
from tests import support_org
from tests import support_servicedesk as sd
from tests.support import model

pytestmark = pytest.mark.django_db

URL = "/settings/zabbix/"
NODE_SELECTOR = 'data-zabbix-token>'


def _row():
    return ZabbixSettings.objects.get(pk=1)


def _admin():
    return support.make_admin()


def _client(user=None):
    return support.logged_in(user or support.make_with_permissions("settings.portal"))


def _queue(name="Мониторинг"):
    return sd.make_queue(support_org.make_unit(name))


def _audit():
    return list(model("core.AuditEvent").objects.filter(action="zabbix.settings_changed").order_by("pk")
                .values_list("before", "after"))


# --- право и меню ------------------------------------------------------------------------------------------------

def test_page_forbidden_without_settings_portal():
    """FR-1201, NFR-870: без `settings.portal` — 403 на GET и все действия POST; строка не меняется."""
    clients = [support.logged_in(support.make_employee()),
               support.logged_in(support.make_with_permissions("settings.security", "servicedesk.manage"))]
    actions = [("save", {"enabled": "1", "allowed_ips": "10.1.2.3"}),
               ("issue", {}), ("rotate", {}), ("revoke", {})]
    for client in clients:
        assert client.get(URL).status_code == 403
        for action, extra in actions:
            response = client.post(URL, {"action": action, **extra})
            assert response.status_code == 403, f"{action}: {response.status_code}"
    row = _row()
    assert (row.enabled, row.token_hash, row.allowed_ips, row.queue_id) == (False, None, [], None)
    assert _audit() == []


def test_menu_item_is_visible_for_admin_and_hidden_without_permission():
    """FR-1201: пункт «Настройки Zabbix» — `/settings/zabbix/`, право `settings.portal`, order 69, значок настроек."""
    from apps.core import extensions
    from apps.core.services import permissions

    admin = _admin()
    items = permissions.menu_for(admin)
    assert [item["title"] for item in items].count("Настройки Zabbix") == 1
    assert next(item for item in items if item["title"] == "Настройки Zabbix")["url"] == URL
    described = [item for func in extensions.registered("menu_items") for item in func()]
    zabbix = next(item for item in described if item["url"] == URL)
    assert (zabbix["title"], zabbix["order"], tuple(zabbix["permissions"]), zabbix["icon"]) == (
        "Настройки Zabbix", 69, ("settings.portal",), "icons/gear.html")
    employee = support.make_employee()
    assert not [item for item in permissions.menu_for(employee) if item["title"] == "Настройки Zabbix"]


# --- чтение страницы ---------------------------------------------------------------------------------------------

def test_page_shows_only_marked_queues_and_token_status():
    """FR-1201, FR-1202: форма и статус токена; в списке очередей только отмеченные узлы."""
    marked = _queue("Мониторинг")
    unmarked = support_org.make_unit("Не очередь Zabbix")
    client = _client()
    response = client.get(URL)
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert 'data-zabbix-form' in body and 'name="allowed_ips"' in body
    assert 'name="enabled"' in body and 'name="queue"' in body
    assert marked.unit.name in body
    assert unmarked.name not in body
    assert "не выпущен" in body
    assert NODE_SELECTOR not in body


# --- сохранение и ошибки формы -----------------------------------------------------------------------------------

def test_save_stores_enabled_queue_and_canonical_addresses():
    """FR-1202, NFR-871: сохранение включённости, очереди и адресов; адреса канонизируются; журнал без токена."""
    actor = _admin()
    service.issue_token(actor=actor)
    queue = _queue()
    client = _client(actor)
    response = client.post(URL, {"action": "save", "enabled": "1", "queue": str(queue.unit_id),
                                 "allowed_ips": "10.1.2.3\n10.0.0.0/8"})
    assert response.status_code == 302 and response["Location"] == URL
    row = _row()
    assert row.enabled is True
    assert row.queue_id == queue.unit_id
    assert row.allowed_ips == ["10.1.2.3/32", "10.0.0.0/8"]
    before, after = _audit()[-1]
    assert after["enabled"] is True and after["queue_id"] == queue.unit_id
    assert "token" not in " ".join(str(part) for part in (before, after)).lower()
    page = client.get(URL)
    assert page.status_code == 200 and "выпущен" in page.content.decode("utf-8")


def test_enable_without_token_shows_form_error():
    """FR-1202: включение без выпущенного токена — ошибка формы, интеграция остаётся выключенной."""
    client = _client()
    response = client.post(URL, {"action": "save", "enabled": "1", "allowed_ips": "10.1.2.3"})
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert 'data-error="enabled"' in body and 'data-code="issue_first"' in body
    assert _row().enabled is False


def test_enable_with_empty_address_list_shows_form_error():
    """FR-1202, NFR-871: с токеном, но пустым списком адресов включение отклоняется ошибкой формы."""
    actor = _admin()
    service.issue_token(actor=actor)
    client = _client(actor)
    response = client.post(URL, {"action": "save", "enabled": "1", "allowed_ips": ""})
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert 'data-error="allowed_ips"' in body and 'data-code="ips_required"' in body
    assert _row().enabled is False


def test_unmarked_queue_is_rejected_by_form():
    """FR-1202: очередь выбирается только из отмеченных узлов; подставленный чужой узел отклоняется."""
    unit = support_org.make_unit("Чужой узел")
    client = _client()
    response = client.post(URL, {"action": "save", "queue": str(unit.pk), "allowed_ips": ""})
    assert response.status_code == 200
    assert 'data-error="queue"' in response.content.decode("utf-8")
    assert _row().queue_id is None


# --- токен -------------------------------------------------------------------------------------------------------

def test_issue_shows_token_once_and_stores_only_sha256():
    """FR-1202, NFR-870: токен показан один раз, в базе SHA-256, при перезагрузке его нет."""
    actor = _admin()
    client = _client(actor)
    response = client.post(URL, {"action": "issue"})
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert NODE_SELECTOR in body
    start = body.index(NODE_SELECTOR) + len(NODE_SELECTOR)
    token = body[start:body.index("<", start)].strip()
    assert token
    assert _row().token_hash == crypto.link_token_hash(token)
    assert token not in (_row().token_hash or "")
    again = client.get(URL).content.decode("utf-8")
    assert token not in again and NODE_SELECTOR not in again


def test_rotate_replaces_token_and_old_one_stops_matching():
    """FR-1202, NFR-870: смена выдаёт новый токен один раз, прежний хэш сразу не совпадает."""
    actor = _admin()
    old = service.issue_token(actor=actor)
    client = _client(actor)
    response = client.post(URL, {"action": "rotate"})
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    start = body.index(NODE_SELECTOR) + len(NODE_SELECTOR)
    new = body[start:body.index("<", start)].strip()
    assert new and new != old
    assert _row().token_hash == crypto.link_token_hash(new)
    assert _row().token_hash != crypto.link_token_hash(old)
    assert new not in client.get(URL).content.decode("utf-8")


def test_revoke_clears_token_and_page_shows_not_issued():
    """FR-1202, NFR-870: отзыв стирает хэш; страница снова показывает «не выпущен» без токена."""
    actor = _admin()
    service.issue_token(actor=actor)
    client = _client(actor)
    response = client.post(URL, {"action": "revoke"})
    assert response.status_code == 302 and response["Location"] == URL
    assert _row().token_hash is None
    body = client.get(URL).content.decode("utf-8")
    assert "не выпущен" in body and NODE_SELECTOR not in body