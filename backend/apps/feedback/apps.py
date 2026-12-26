from django.apps import AppConfig


class FeedbackConfig(AppConfig):
    name = "apps.feedback"
    label = "feedback"
    verbose_name = "Обратная связь"

    def ready(self):
        from apps.core import extensions
        from apps.feedback import audit_labels, menu, notify_kinds
        from apps.feedback.services import files

        extensions.register("menu_items", menu.menu_items)
        extensions.register("audit_labels", audit_labels.audit_labels)
        extensions.register("notification_kinds", notify_kinds.notification_kinds)
        extensions.register("file_purposes", files.file_purposes)
