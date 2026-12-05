from django.apps import AppConfig


class AnnouncementsConfig(AppConfig):
    name = "apps.announcements"
    label = "announcements"
    verbose_name = "Автосообщения"

    def ready(self):
        from apps.core import events
        from apps.announcements import report_notify

        events.subscribe("core.user_activated", _on_activated)
        events.subscribe("core.user_dismissed", _on_dismissed)
        events.subscribe("org.report_submitted", report_notify.on_submitted)
        events.subscribe("org.report_confirmed", report_notify.on_confirmed)
        events.subscribe("org.report_due", report_notify.on_due)


def _on_activated(**data):
    from apps.announcements import services

    services.on_activated(**data)


def _on_dismissed(**data):
    from apps.announcements import services

    services.on_dismissed(**data)
