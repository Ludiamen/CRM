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


def _on_access_changed(*, user_ids=None, **_):
    """Пересчитывает согласующих незавершённых заявок после изменения доступа (FR-1050)."""
    from apps.org.services import absences

    absences.resync_pending(user_ids)

