from django.apps import AppConfig


class TasksConfig(AppConfig):
    name = "apps.tasks"
    label = "tasks"
    verbose_name = "Задачи"


    def ready(self):
        from apps.core import extensions
        from apps.core.services.access_events import access_changing, access_revoked
        from apps.tasks import custom_entities, favorites
        from apps.tasks.extensions import register_all
        from apps.tasks.services import time_entries

        register_all()
        extensions.register("favorite_targets", favorites.favorite_targets)
        extensions.register("custom_field_entities", custom_entities.custom_field_entities)
        access_changing.connect(time_entries.on_access_changing, dispatch_uid="tasks-time-access-lock")
        access_revoked.connect(time_entries.on_access_revoked, dispatch_uid="tasks-time-revocation")
