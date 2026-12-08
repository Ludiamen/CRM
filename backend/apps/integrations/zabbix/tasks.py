"""Ночные задания интеграции Zabbix (PLAN-034, T-34012; FR-1211, NFR-874).

Строка события хранится один год; тело запроса не сохраняется, поэтому удаляются
только технические поля. Заявки, лента и журнал портала не затрагиваются:
`ZabbixEvent.ticket` — `SET_NULL`, поэтому удаление технической строки не трогает заявку.
"""
from datetime import timedelta

from django.utils import timezone

RETENTION_DAYS = 365


def zabbix_retention(now=None) -> int:
    """Удалить события Zabbix старше года по `created_at`; вернуть число удалённых строк.

    Идемпотентно: повторный запуск ничего не находит. Заявки и журнал не меняются.
    """
    from apps.integrations.zabbix.models import ZabbixEvent

    moment = now or timezone.now()
    cutoff = moment - timedelta(days=RETENTION_DAYS)
    deleted, _ = ZabbixEvent.objects.filter(created_at__lt=cutoff).delete()
    return deleted