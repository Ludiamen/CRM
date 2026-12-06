from django.apps import AppConfig


class DiskConfig(AppConfig):
    name = "apps.disk"
    label = "disk"
    verbose_name = "Диск"

    def ready(self):
        from apps.disk.extensions import register_all

        register_all()