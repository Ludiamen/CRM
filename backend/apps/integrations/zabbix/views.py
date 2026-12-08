"""Webhook Zabbix: приём, авторизация и разбор события (PLAN-034, T-34004/T-34005).

`POST /api/zabbix/events/` — только POST и JSON, CSRF отключён. Порядок проверок
фиксирован: 503 (выключено/не настроено) → 401 (bearer-токен по SHA-256) → 403
(адрес клиента не входит в список) → 429 (больше 60 запросов в минуту на пару
«токен + IP») → 400 (тело и поля). Ошибки — только `{"error": "код"}` без
подробностей; токен, тело и ссылка никуда не попадают. Успех —
`{"result": "opened"|"duplicate"|"closed"|"ignored", "ticket": <номер или null>}`.

Журнал `zabbix.event_rejected` пишется только после проверок токена, адреса и
частоты: анонимный или чужой поток не раздувает журнал. `disabled`,
`not_configured`, 401, 403 и 429 не журналируются.
"""
import hmac
import ipaddress
import json

from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.core.services import audit, crypto
from apps.integrations.zabbix.services import events as event_service
from apps.integrations.zabbix.services import settings as settings_service

RATE_LIMIT = 60
RATE_WINDOW = 70
RETRY_AFTER = str(RATE_WINDOW)
OBJECT_TYPE = "zabbix.event"
REJECT_ACTION = "zabbix.event_rejected"


def _refusal(status: int, code: str) -> JsonResponse:
    """Отказ `{"error": код}` без причины, хоста и подсказок."""
    return JsonResponse({"error": code}, status=status)


def _bearer(request) -> str:
    """Токен из `Authorization: Bearer <токен>`; иная схема — пустая строка."""
    scheme, _, value = (request.headers.get("Authorization") or "").partition(" ")
    token = value.strip()
    return token if scheme.strip().lower() == "bearer" and token else ""


def _address_allowed(networks, client_ip: str) -> bool:
    """Адрес клиента входит в разрешённые сети v4/v6; пустой список и мусор — отказ."""
    if not client_ip:
        return False
    try:
        address = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    for value in networks or []:
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError:
            continue
        if network.version == address.version and address in network:
            return True
    return False


def _allowed(token_hash: str, client_ip: str) -> bool:
    """Предел 60 запросов в минуту на пару «токен + IP»; ключ живёт ~70 секунд."""
    key = f"zabbix:rate:{token_hash[:8]}:{client_ip}"
    try:
        hits = cache.incr(key)
    except ValueError:
        cache.add(key, 1, RATE_WINDOW)
        hits = 1
    return hits <= RATE_LIMIT


def _too_big(request) -> bool:
    """`CONTENT_LENGTH` больше 64 КБ — отказ ещё до чтения тела (NFR-868)."""
    raw = request.META.get("CONTENT_LENGTH") or ""
    try:
        return int(raw) > event_service.MAX_BODY
    except (TypeError, ValueError):
        return False


def _reject(request, data) -> JsonResponse:
    """400 и запись `zabbix.event_rejected` с причиной и известным event_id, без тела."""
    event_id = event_service.known_event_id(data)
    address = getattr(request, "client_ip", "")
    audit.record(REJECT_ACTION, object_type=OBJECT_TYPE, object_id=event_id or "",
                 after={"reason": "bad_request", "event_id": event_id, "address": address}, ip=address)
    return _refusal(400, "bad_request")


@csrf_exempt
@require_POST
def events(request):
    """`POST /api/zabbix/events/` — принять событие Zabbix (FR-1201, FR-1203, FR-1204)."""
    row = settings_service.get()
    if not row.enabled:
        return _refusal(503, "disabled")
    if not row.token_hash:
        return _refusal(503, "not_configured")

    token = _bearer(request)
    if not token or not hmac.compare_digest(crypto.link_token_hash(token), row.token_hash):
        return _refusal(401, "unauthorized")

    client_ip = getattr(request, "client_ip", "")
    if not _address_allowed(row.allowed_ips, client_ip):
        return _refusal(403, "forbidden")

    if not _allowed(row.token_hash, client_ip):
        response = _refusal(429, "rate_limited")
        response["Retry-After"] = RETRY_AFTER
        return response

    if request.content_type != "application/json" or _too_big(request):
        return _reject(request, None)
    try:
        body = request.body
    except RequestDataTooBig:
        return _reject(request, None)
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _reject(request, None)
    if not isinstance(data, dict):
        return _reject(request, None)
    try:
        result, ticket = event_service.ingest(data, body_hash=event_service.payload_hash(body), address=client_ip)
    except event_service.ZabbixEventError:
        return _reject(request, data)
    except event_service.IngestUnavailable as error:
        return _refusal(503, error.code)
    return JsonResponse({"result": result, "ticket": ticket.number if ticket is not None else None})
