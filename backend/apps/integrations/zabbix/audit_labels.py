"""Подписи журнала интеграции Zabbix (PLAN-034, T-34009; FR-1210, NFR-872).

Точка `audit_labels` ядра: действия `zabbix.*`, ключи «было / стало» и виды объектов.
Токен, тело запроса, подпись, ссылка с параметрами и персональные данные сюда не попадают.
"""


def audit_labels() -> dict:
    """Подписи действий, полей и видов объектов Zabbix в журнале (FR-1210)."""
    return {
        "actions": {
            "zabbix.settings_changed": "Настройки Zabbix изменены",
            "zabbix.event_opened": "Событие Zabbix открыло заявку",
            "zabbix.event_closed": "Событие Zabbix закрыло заявку",
            "zabbix.event_duplicate": "Повтор события Zabbix",
            "zabbix.event_rejected": "Событие Zabbix отклонено",
        },
        "fields": {
            "event_id": "идентификатор события",
            "host": "хост",
            "ticket": "номер заявки",
            "reason": "причина",
            "address": "адрес",
            "queue_id": "номер очереди",
            "allowed_ips": "разрешённые адреса",
            "token_present": "токен",
        },
        "object_types": {
            "zabbix.settings": "настройки Zabbix",
            "zabbix.event": "событие Zabbix",
        },
        "values": {},
    }