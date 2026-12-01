from django.apps import AppConfig


class GroupsConfig(AppConfig):
    name = "apps.groups"
    label = "groups"
    verbose_name = "Группы и проекты"

    def ready(self):
        from apps.groups.extensions import register_all

        register_all()
