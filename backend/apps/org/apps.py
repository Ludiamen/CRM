from django.apps import AppConfig


class OrgConfig(AppConfig):
    name = "apps.org"
    label = "org"
    verbose_name = "Оргструктура"

    def ready(self):
        from apps.core import events
        from apps.org.extensions import register_all

        register_all()
        events.subscribe("access.changed", _on_access_changed)
        events.subscribe("core.user_activated", _on_user_activated)
        events.subscribe("core.user_dismissed", _on_user_dismissed)


def _on_access_changed(*, user_ids=None, **_):
    """Пересчитывает согласующих незавершённых заявок после изменения доступа (FR-1050)."""
    from apps.org.services import absences

    absences.resync_pending(user_ids)


def _on_user_activated(**data):
    from apps.org.services import announcements

    announcements.on_activated(**data)


def _on_user_dismissed(**data):
    from apps.org.services import announcements

    announcements.on_dismissed(**data)
