"""T-34004: webhook Zabbix — метод, CSRF, токен, адреса, лимит и ответы (PLAN-034; FR-1201, FR-1203, NFR-867…NFR-869, NFR-871).

`POST /api/zabbix/events/` принимает только POST и JSON; порядок проверок —
503 (выключено/не настроено) → 401 (bearer-токен) → 403 (адрес) → 429 (частота) →
400 (тело). Ошибки — только `{"error": "код"}`. Валидное событие получает
`{"result": "opened"|"duplicate"|"closed"|"ignored", "ticket": …}`; здесь
проверяются только авторизация и ответы, жизненный цикл — в
`test_zabbix_lifecycle.py`. Журнал `zabbix.event_rejected` пишется только после
проверок токена, адреса и частоты — 401/403/429/503 его не пополняют.
"""
import json

import pytest
from django.core.cache import cache
from django.test import Client

from apps.core.services import crypto
from apps.integrations.zabbix.models import ZabbixSettings
from apps.integrations.zabbix.services import settings as settings_service
from tests import support, support_org
from tests import support_servicedesk as sd
from tests.support import model

pytestmark = pytest.mark.django_db

URL = "/api/zabbix/events/"
IP = "10.1.2.3"
OTHER_IP = "10.1.2.4"
RATE_LIMIT = 60


def _event(**overrides) -> dict:
    payload = {
        "event_id": "123456",
        "status": "PROBLEM",
        "host": "srv-01",
        "trigger": "Диск заполнен",
        "severity": "High",
        "occurred_at": "2026-12-08T10:15:00",
        "url": "https://zabbix.example.invalid/tr_events.php?eventid=123456",
    }
    payload.update(overrides)
    return payload


def _token(*, ips=(f"{IP}/32",), enabled=True, token_hash="keep") -> str:
    """Готовая строка настроек: токен выпущен; включённость, адреса, хэш и очередь — заданные."""
    token = settings_service.issue_token(actor=support.make_admin())
    unit = support_org.make_unit("Мониторинг")
    sd.make_queue(unit=unit)
    values = {"enabled": enabled, "queue": unit}
    if token_hash == "keep":
        values["token_hash"] = crypto.link_token_hash(token)
    else:
        values["token_hash"] = token_hash
    if ips is not None:
        values["allowed_ips"] = list(ips)
    ZabbixSettings.objects.filter(pk=1).update(**values)
    return token


def _post(payload=None, token=None, *, ip=IP, raw=None, content_type="application/json", client=None, **extra):
    caller = client or support.make_client(ip=ip)
    body = raw if raw is not None else json.dumps(_event() if payload is None else payload)
    headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token is not None else {}
    return caller.post(URL, data=body, content_type=content_type, **headers, **extra)


def _rejected():
    return model("core.AuditEvent").objects.filter(action="zabbix.event_rejected")


# --- метод и CSRF -----------------------------------------------------------------------------------------------

def test_get_is_not_allowed():
    """FR-1203: маршрут принимает только POST."""
    _token()
    response = support.make_client(ip=IP).get(URL)
    assert response.status_code == 405


def test_csrf_is_exempt_for_webhook():
    """FR-1203: CSRF отключён — запрос без cookie и токена проходит проверку и обрабатывается."""
    token = _token()
    caller = Client(enforce_csrf_checks=True, REMOTE_ADDR=IP)
    response = _post(token=token, client=caller)
    assert response.status_code == 200
    assert json.loads(response.content)["result"] == "opened"


# --- 503: выключено и не настроено ------------------------------------------------------------------------------

def test_disabled_integration_is_503():
    """FR-1203: выключенная интеграция — 503 `disabled`, журнал не пополняется."""
    _token(enabled=False)
    response = _post(token=crypto.new_link_code())
    assert response.status_code == 503
    assert json.loads(response.content) == {"error": "disabled"}
    assert _rejected().count() == 0


def test_enabled_without_token_is_503_not_configured():
    """FR-1203: включено, но токен отозван — 503 `not_configured`, без журнала."""
    token = crypto.new_link_code()
    _token(token_hash=None)
    response = _post(token=token)
    assert response.status_code == 503
    assert json.loads(response.content) == {"error": "not_configured"}
    assert _rejected().count() == 0


# --- 401: bearer-токен ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("header", ["", "Token abc", "Bearer", "Basic dXNlcg=="])
def test_malformed_authorization_is_401(header):
    """FR-1203, NFR-870: без заголовка и с чужой схемой — 401 без подробностей и журнала."""
    _token()
    response = support.make_client(ip=IP).post(URL, data=json.dumps(_event()), content_type="application/json",
                                               HTTP_AUTHORIZATION=header)
    assert response.status_code == 401
    assert json.loads(response.content) == {"error": "unauthorized"}
    assert _rejected().count() == 0


def test_unknown_token_is_401():
    """FR-1203, NFR-870: неверный токен — 401, ответ не различает причину."""
    _token()
    response = _post(token=crypto.new_link_code())
    assert response.status_code == 401
    assert json.loads(response.content) == {"error": "unauthorized"}
    assert _rejected().count() == 0


def test_expired_token_after_rotation_is_401():
    """NFR-870: смена токена гасит прежний немедленно."""
    old = _token()
    new = settings_service.rotate_token(actor=support.make_admin())
    assert _post(token=old).status_code == 401
    assert _post(token=new).status_code == 200


# --- 403: список адресов (NFR-871) ------------------------------------------------------------------------------

@pytest.mark.parametrize("ips, ip", [
    (["192.0.2.0/24"], IP),                      # IPv4 не входит в сеть
    (["10.1.2.0/24"], "10.1.3.3"),               # IPv4 вне подсети
    (["2001:db8::/32"], "2001:db9::5"),          # IPv6 вне подсети
    ([], IP),                                    # пустой список — отказ всем
    (["10.1.2.300/24"], IP),                     # мусор в списке не открывает доступ
])
def test_address_outside_list_is_403(ips, ip):
    """NFR-871: адрес не из списка (и пустой список) — 403 `forbidden`, без журнала."""
    token = _token(ips=ips)
    response = _post(token=token, ip=ip)
    assert response.status_code == 403
    assert json.loads(response.content) == {"error": "forbidden"}
    assert _rejected().count() == 0


@pytest.mark.parametrize("ips, ip", [
    ([f"{IP}/32"], IP),                          # одиночный IPv4
    (["10.1.2.0/24"], IP),                       # IPv4 CIDR
    (["2001:db8::1/128"], "2001:db8::1"),        # одиночный IPv6
    (["2001:db8::/32"], "2001:db8:1::9"),        # IPv6 CIDR
    (["192.0.2.0/24", f"{IP}/32"], IP),          # совпадение по второй сети
])
def test_address_inside_list_is_allowed(ips, ip):
    """NFR-871: IPv4/IPv6, одиночные и CIDR — совпадение пропускает событие."""
    token = _token(ips=ips)
    response = _post(token=token, ip=ip)
    assert response.status_code == 200
    assert json.loads(response.content)["result"] == "opened"


# --- 429: предел 60 в минуту на пару «токен + IP» -----------------------------------------------------------------

def _rate_key(token, ip=IP):
    return f"zabbix:rate:{crypto.link_token_hash(token)[:8]}:{ip}"


def test_rate_limit_is_sixty_per_minute_per_token_and_ip():
    """NFR-869: первый запрос создаёт счётчик пары; на 61-м (счётчик уже 60) — 429 и `Retry-After`."""
    token = _token()
    cache.set(_rate_key(token), RATE_LIMIT, 70)
    response = _post(token=token)
    assert response.status_code == 429
    assert json.loads(response.content) == {"error": "rate_limited"}
    assert response["Retry-After"] == "70"
    assert cache.get(_rate_key(token)) == RATE_LIMIT + 1
    assert _rejected().count() == 0


def test_rate_counter_is_created_with_ttl_and_lives_per_ip():
    """NFR-869: ключ считается по паре «токен + IP»; другой IP имеет свой счётчик."""
    token = _token(ips=["10.1.2.0/24"])
    assert _post(token=token).status_code == 200
    assert cache.get(_rate_key(token)) == 1
    cache.set(_rate_key(token), RATE_LIMIT, 70)
    assert _post(token=token, ip=OTHER_IP).status_code == 200
    assert cache.get(_rate_key(token, OTHER_IP)) == 1


# --- 400: тело (NFR-868) ----------------------------------------------------------------------------------------

def test_bad_json_is_400_and_audited_after_auth():
    """NFR-868, FR-1210: битый JSON — 400 и одна запись отказа без тела и ссылки."""
    token = _token()
    response = _post(token=token, raw="{не json")
    assert response.status_code == 400
    assert json.loads(response.content) == {"error": "bad_request"}
    rows = list(_rejected().values_list("after", flat=True))
    assert len(rows) == 1
    assert rows[0]["reason"] == "bad_request"
    assert "не json" not in json.dumps(rows[0], ensure_ascii=False)


def test_non_object_json_is_400():
    """NFR-868: JSON-массив вместо объекта — 400."""
    token = _token()
    assert _post(token=token, payload=[_event()]).status_code == 400


def test_non_json_content_type_is_400():
    """FR-1203: нужен `Content-Type: application/json`; форма — 400 после авторизации."""
    token = _token()
    response = _post(token=token, content_type="application/x-www-form-urlencoded")
    assert response.status_code == 400
    assert _rejected().count() == 1


def test_body_over_64_kib_is_400_without_reading():
    """NFR-868: тело больше 64 КБ — 400, тело не разбирается."""
    token = _token()
    raw = "{" + " " * 65600 + "}"
    response = _post(token=token, raw=raw)
    assert response.status_code == 400
    assert json.loads(response.content) == {"error": "bad_request"}
    assert _rejected().count() == 1


def test_request_data_too_big_is_caught(settings):
    """NFR-868: `RequestDataTooBig` от Django тоже даёт 400, а не 500."""
    token = _token()
    settings.DATA_UPLOAD_MAX_MEMORY_SIZE = 10
    response = _post(token=token)
    assert response.status_code == 400
    assert json.loads(response.content) == {"error": "bad_request"}


def test_auth_failures_do_not_fill_journal():
    """FR-1210: 401, 403, 429 и 503 не пишут `zabbix.event_rejected` — только после проверок."""
    token = _token()
    _post(token=crypto.new_link_code())                       # 401
    _post(token=token, ip="192.0.2.99")                       # 403
    cache.set(_rate_key(token), RATE_LIMIT, 70)
    _post(token=token)                                        # 429
    assert _rejected().count() == 0


# --- 200: событие обработано --------------------------------------------------------------------------------------

def test_valid_event_opens_ticket_and_event_row():
    """FR-1207: валидный PROBLEM получает 200 `opened`, появляются строка события и заявка."""
    token = _token()
    response = _post(token=token)
    assert response.status_code == 200
    data = json.loads(response.content)
    assert data["result"] == "opened" and isinstance(data["ticket"], int)
    assert model("zabbix.ZabbixEvent").objects.count() == 1
    assert model("servicedesk.Ticket").objects.count() == 1
    assert _rejected().count() == 0