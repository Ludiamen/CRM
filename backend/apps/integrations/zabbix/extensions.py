"""Регистрации интеграции Zabbix в точках расширения ядра (PLAN-034, T-34002).

Меню — пункт «Настройки Zabbix» (`settings.portal`, order 69, значок настроек),
журнал — подписи `zabbix.*`. Модели здесь не импортируются.
"""


def menu_items() -> list[dict]:
    """Пункт администратора между «Статистикой поиска» (68) и «Безопасностью» (70)."""
    return [
        {"permissions": ("settings.portal",), "url": "/settings/zabbix/", "title": "Настройки Zabbix",
         "icon": "icons/gear.html", "order": 69},
    ]


def register_all() -> None:
    """Зарегистрировать точки интеграции: меню и подписи журнала."""
    from apps.core import extensions
    from apps.integrations.zabbix import audit_labels

    extensions.register("menu_items", menu_items)
    extensions.register("audit_labels", audit_labels.audit_labels)