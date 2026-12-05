from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Ядро портала"

    def ready(self):
        # сигналы сброса кэша прав
        from apps.core import custom_entities, extensions, notify_kinds, top_bar
        from apps.core.services import permissions, staff_search  # noqa: F401

        extensions.register("notification_kinds", notify_kinds.notification_kinds)
        extensions.register("search_providers", staff_search.search_providers)
        extensions.register("custom_field_entities", custom_entities.custom_field_entities)
        extensions.register("top_bar_items", top_bar.top_bar_items)
