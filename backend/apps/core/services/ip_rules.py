"""Ручной стоп-лист IP (PLAN-027, FR-1087…FR-1089).

Правила — данные: адрес или подсеть IPv4/IPv6, причина, необязательный срок.
Действующее правило закрывает весь портал до представления. Автоматические
временные блокировки входа (`core.services.lockout`) не смешиваются с ним.
"""
import ipaddress
import logging

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.core.models import IPRule

from . import audit

log = logging.getLogger(__name__)

CACHE_KEY = "iprules:v1"
CACHE_SECONDS = 3600


class IPRuleError(ValueError):
    """Правило не принято; текст — для формы."""


def parse_address(text: str):
    """Сеть из адреса или CIDR; одиночный адрес — /32 или /128. Ошибка — `IPRuleError`."""
    value = (text or "").strip()
    if not value:
        raise IPRuleError("Введите адрес или подсеть.")
    try:
        return ipaddress.ip_network(value, strict=False)
    except ValueError:
        raise IPRuleError("Нужен адрес IPv4/IPv6 или подсеть, например 203.0.113.10 или 10.0.0.0/8.") from None


def _active_networks() -> list:
    """Действующие сети; кэш — строки правил, ошибка Valkey — чтение из базы."""
    cached = cache.get(CACHE_KEY)
    if cached is not None:
        values = cached
    else:
        now = timezone.now()
        values = list(IPRule.objects.filter(expires_at__isnull=True).values_list("address", flat=True))
        values += list(IPRule.objects.filter(expires_at__gt=now).values_list("address", flat=True))
        try:
            cache.set(CACHE_KEY, values, CACHE_SECONDS)
        except Exception:  # noqa: BLE001 — потеря кэша не должна ломать портал
            pass
    networks = []
    for value in values:
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            log.warning("bad ip rule skipped")
    return networks


def matches(client_ip: str) -> bool:
    """Попадает ли адрес под действующее правило; пустой или неверный адрес — нет."""
    if not client_ip:
        return False
    try:
        address = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    try:
        networks = _active_networks()
    except Exception as exc:  # noqa: BLE001 — сбой чтения правил не блокирует весь портал
        log.error("ip rules unavailable: error=%s", type(exc).__name__)
        return False
    return any(address in network for network in networks if network.version == address.version)


def forget() -> None:
    cache.delete(CACHE_KEY)


def create(*, address: str, comment: str = "", expires_at=None, actor, ip=None) -> IPRule:
    network = parse_address(address)
    with transaction.atomic():
        if IPRule.objects.filter(address=str(network)).exists():
            raise IPRuleError("Такое правило уже есть.")
        rule = IPRule.objects.create(address=str(network), comment=(comment or "").strip(), expires_at=expires_at,
                                     created_by=actor)
        audit.record("ip_rule.created", actor=actor, object_type="ip_rule", object_id=rule.pk,
                     after={"address": rule.address, "comment": rule.comment,
                            "expires_at": expires_at.isoformat() if expires_at else None}, ip=ip)
        transaction.on_commit(forget)
    return rule


def remove(rule: IPRule, *, actor, ip=None) -> None:
    with transaction.atomic():
        audit.record("ip_rule.deleted", actor=actor, object_type="ip_rule", object_id=rule.pk,
                     before={"address": rule.address, "comment": rule.comment}, ip=ip)
        rule.delete()
        transaction.on_commit(forget)


def self_matches(address: str, client_ip: str) -> bool:
    """Попадает ли текущий адрес администратора под новое правило."""
    network = parse_address(address)
    try:
        current = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    return current in network


def purge_expired(now=None) -> int:
    """Удаляет правила с истёкшим сроком; повторный запуск ничего не меняет."""
    moment = now or timezone.now()
    with transaction.atomic():
        deleted, _ = IPRule.objects.filter(expires_at__lte=moment).delete()
        if deleted:
            transaction.on_commit(forget)
    return deleted