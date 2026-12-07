from django.apps import AppConfig


class CollabsConfig(AppConfig):
    name = "apps.collabs"
    label = "collabs"
    verbose_name = "Коллабы"

    def ready(self):
        from apps.collabs.extensions import register_all

        register_all()