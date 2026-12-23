"""Приложение «Встречи» (срез 016, PLAN-016, T-16001).

Регистрирует точки расширения ядра: меню, каталог уведомлений, подписи журнала, сброс стенда и
запрет удаления узла с событиями. Новых точек `core.extensions.POINTS` приложение не заводит.
"""
from django.apps import AppConfig


class CalendarConfig(AppConfig):
    name = "apps.calendar"
    label = "calendar"
    verbose_name = "Встречи"

    def ready(self):
        from apps.core import extensions

        from . import audit_labels, mail_renderers, menu, notify_kinds, stand, units

        extensions.register("menu_items", menu.menu_items)
        extensions.register("notification_kinds", notify_kinds.notification_kinds)
        extensions.register("audit_labels", audit_labels.audit_labels)
        extensions.register("stand_reset", stand.stand_reset)
        extensions.register("unit_usage", units.unit_usage)
        extensions.register("mail_renderers", mail_renderers.renderers)
        from apps.core import events
        from apps.calendar.services import external

        events.subscribe("core.user_dismissed", external.on_user_dismissed)
