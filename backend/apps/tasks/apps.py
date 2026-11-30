from django.apps import AppConfig


class TasksConfig(AppConfig):
    name = "apps.tasks"
    label = "tasks"
    verbose_name = "Задачи"


    def ready(self):
        from apps.core import extensions
        from apps.tasks.extensions import register_all
        from apps.tasks.services import time_entries

        register_all()
        extensions.register("access_revocation", time_entries.record_revocation)
