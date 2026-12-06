"""Регистрации генератора документов (SPEC-031)."""
from apps.core.extensions import FilePurpose


def menu_items() -> list[dict]:
    return [
        {"permissions": ("documents.use",), "url": "/documents/", "title": "Документы",
         "icon": "icons/lists.html", "order": 6},
    ]


def file_purposes() -> list:
    from apps.documents.services import files

    return [FilePurpose(purpose="doc_template", still_waiting=files.still_waiting,
                        clean=files.clean, found=files.found)]


def register_all() -> None:
    from apps.core import extensions
    from apps.documents import audit_labels

    extensions.register("menu_items", menu_items)
    extensions.register("file_purposes", file_purposes)
    extensions.register("audit_labels", audit_labels.audit_labels)