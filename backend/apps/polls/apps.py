from django.apps import AppConfig


class PollsConfig(AppConfig):
    name = "apps.polls"
    label = "polls"
    verbose_name = "Опросы"

    def ready(self):
        from apps.core import extensions
        from apps.polls import audit_labels, menu, notify_kinds

        extensions.register("menu_items", menu.menu_items)
        extensions.register("audit_labels", audit_labels.audit_labels)
        extensions.register("notification_kinds", notify_kinds.notification_kinds)
