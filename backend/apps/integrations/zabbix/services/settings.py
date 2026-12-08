"""Настройка интеграции Zabbix и токен приёма событий (PLAN-034, T-34002; FR-1202, NFR-870, NFR-871).

Строка одна (`pk=1`), читается `select_for_update`. Список адресов канонизируется
через `ip_rules.parse_address`: одиночный адрес — `/32` или `/128`, дубликаты
убираются. Токен — 32 случайных байта (`secrets.token_urlsafe(32)`), в базе только
SHA-256; открытое значение возвращается один раз и нигде не журналируется.
"""
import re

from django.db import transaction

from apps.core.services import audit, crypto, ip_rules
from apps.core.services.ip_rules import IPRuleError
from apps.integrations.zabbix.models import ZabbixSettings

OBJECT_TYPE = "zabbix.settings"
OBJECT_ID = "1"
QUEUE_NAME = "Мониторинг"
_SPLIT = re.compile(r"[,\n;]")


class ZabbixSettingsError(ValueError):
    """Отказ службы настроек: код, поле формы и готовый текст."""

    TEXTS = {
        "bad_ip": "Нужен адрес IPv4/IPv6 или подсеть, например 203.0.113.10 или 10.0.0.0/8.",
        "bad_queue": "Очередь задаётся номером отмеченного узла структуры.",
        "not_queue": "Этот узел не отмечен очередью сервис-деска.",
        "issue_first": "Сначала выпустите токен: без него интеграция не включается.",
        "ips_required": "Укажите хотя бы один разрешённый адрес: пустой список отклоняет все запросы.",
        "already_issued": "Токен уже выпущен: смените его или отзовите.",
    }

    def __init__(self, code: str, field: str = "", params: dict | None = None):
        self.code = code
        self.field = field
        self.params = dict(params or {})
        super().__init__(self.message)

    @property
    def message(self) -> str:
        text = self.TEXTS.get(self.code, "")
        return text.format(**self.params) if self.params else text


def get() -> ZabbixSettings:
    """Единственная строка настроек (`pk=1`), создаётся миграцией."""
    return ZabbixSettings.objects.get(pk=1)


def parse_allowlist(value) -> list[str]:
    """Канонические сети из строки через запятую/точку с запятой/перевод строки или списка строк.

    Одиночный адрес становится `/32` или `/128`, дубликаты убираются с сохранением
    порядка. Неверный адрес — `ZabbixSettingsError("bad_ip")`.
    """
    if value is None:
        return []
    items = [value] if isinstance(value, str) else list(value)
    parts = []
    for item in items:
        parts.extend(_SPLIT.split(str(item)))
    found = []
    for part in parts:
        if not part.strip():
            continue
        try:
            network = ip_rules.parse_address(part)
        except IPRuleError as error:
            raise ZabbixSettingsError("bad_ip", field="allowed_ips", params={"value": part.strip()}) from error
        canonical = str(network)
        if canonical not in found:
            found.append(canonical)
    return found


def _unit_id(queue) -> int | None:
    """Номер узла из значения формы: пусто, число, строка-число или запись с `pk`."""
    if queue is None or queue == "":
        return None
    pk = getattr(queue, "pk", None)
    if pk is not None:
        return int(pk)
    if isinstance(queue, int):
        return queue
    text = str(queue).strip()
    if not text.isdigit():
        raise ZabbixSettingsError("bad_queue", field="queue")
    return int(text)


def update(*, enabled, queue, allowed_ips, actor, ip=None) -> ZabbixSettings:
    """Сохранить включённость, очередь и список адресов; журнал `zabbix.settings_changed`.

    Включение без токена или с пустым списком адресов отклоняется; очередь должна
    быть отмечена очередью сервис-деска. Ошибка — `ZabbixSettingsError`.
    """
    new_enabled = bool(enabled)
    ips = parse_allowlist(allowed_ips)
    unit_id = _unit_id(queue)
    from apps.servicedesk.services import queues

    if unit_id is not None and not queues.is_queue(unit_id):
        raise ZabbixSettingsError("not_queue", field="queue")
    with transaction.atomic():
        row = ZabbixSettings.objects.select_for_update(of=("self",)).get(pk=1)
        if new_enabled and not row.token_hash:
            raise ZabbixSettingsError("issue_first", field="enabled")
        if new_enabled and not ips:
            raise ZabbixSettingsError("ips_required", field="allowed_ips")
        before, after = {}, {}
        if row.enabled != new_enabled:
            before["enabled"], after["enabled"] = row.enabled, new_enabled
            row.enabled = new_enabled
        if row.queue_id != unit_id:
            before["queue_id"], after["queue_id"] = row.queue_id, unit_id
            row.queue_id = unit_id
        if list(row.allowed_ips or []) != ips:
            before["allowed_ips"], after["allowed_ips"] = list(row.allowed_ips or []), ips
            row.allowed_ips = ips
        if after:
            row.updated_by = actor
            row.save()
            audit.record("zabbix.settings_changed", actor=actor, object_type=OBJECT_TYPE, object_id=OBJECT_ID,
                         before=before, after=after, ip=ip)
        return row


def _new_token() -> tuple[str, str]:
    """Открытый токен (32 случайных байта) и его SHA-256."""
    token = crypto.new_link_code()
    return token, crypto.link_token_hash(token)


def issue_token(*, actor, ip=None) -> str:
    """Выпустить первый токен и вернуть открытое значение один раз; журнал без токена."""
    token, token_hash = _new_token()
    with transaction.atomic():
        row = ZabbixSettings.objects.select_for_update(of=("self",)).get(pk=1)
        if row.token_hash:
            raise ZabbixSettingsError("already_issued", field="token")
        row.token_hash = token_hash
        row.updated_by = actor
        row.save()
        audit.record("zabbix.settings_changed", actor=actor, object_type=OBJECT_TYPE, object_id=OBJECT_ID,
                     before={"token_present": False}, after={"token_present": True}, ip=ip)
    return token


def rotate_token(*, actor, ip=None) -> str:
    """Заменить токен: прежний сразу недействителен; открытое значение возвращается один раз."""
    token, token_hash = _new_token()
    with transaction.atomic():
        row = ZabbixSettings.objects.select_for_update(of=("self",)).get(pk=1)
        before = bool(row.token_hash)
        row.token_hash = token_hash
        row.updated_by = actor
        row.save()
        audit.record("zabbix.settings_changed", actor=actor, object_type=OBJECT_TYPE, object_id=OBJECT_ID,
                     before={"token_present": before}, after={"token_present": True}, ip=ip)
    return token


def revoke_token(*, actor, ip=None) -> ZabbixSettings:
    """Отозвать токен (`token_hash=None`); повторный отзыв ничего не меняет."""
    with transaction.atomic():
        row = ZabbixSettings.objects.select_for_update(of=("self",)).get(pk=1)
        if not row.token_hash:
            return row
        row.token_hash = None
        row.updated_by = actor
        row.save()
        audit.record("zabbix.settings_changed", actor=actor, object_type=OBJECT_TYPE, object_id=OBJECT_ID,
                     before={"token_present": True}, after={"token_present": False}, ip=ip)
    return row


def is_configured() -> bool:
    """Включено, токен выпущен и список адресов непуст — настройка готова к приёму."""
    row = get()
    return bool(row.enabled and row.token_hash and row.allowed_ips)


def queue_unit_id() -> int | None:
    """Очередь заявок: выбранная в настройке, иначе отмеченная очередью «Мониторинг»."""
    row = get()
    from apps.org.services.structure import name_key
    from apps.servicedesk.services import queues

    if row.queue_id is not None and queues.is_queue(row.queue_id):
        return row.queue_id
    wanted = name_key(QUEUE_NAME)
    for ref in queues.marked_units():
        if name_key(ref.name) == wanted:
            return ref.id
    return None