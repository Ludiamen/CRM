from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    name = "apps.documents"
    label = "documents"
    verbose_name = "Документы"

    def ready(self):
        from apps.documents.extensions import register_all

        register_all()