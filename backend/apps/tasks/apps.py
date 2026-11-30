from django.apps import AppConfig


class TasksConfig(AppConfig):
    name = "apps.tasks"
    label = "tasks"
    verbose_name = "Задачи"


    def ready(self):
        from apps.core.services.access_events import access_revoked
        from apps.tasks.extensions import register_all
        from apps.tasks.services import time_entries

        register_all()
        access_revoked.connect(time_entries.on_access_revoked, dispatch_uid="tasks-time-revocation")
