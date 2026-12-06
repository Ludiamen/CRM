"""Назначение `doc_template` в точке `file_purposes` (SPEC-031)."""
from apps.core.models import StoredFile
from apps.core.services import uploads

from ..models import DocumentTemplate


def still_waiting(stored: StoredFile) -> bool:
    return DocumentTemplate.objects.filter(file=stored).exists()


def clean(stored: StoredFile) -> list:
    return uploads.move(stored, StoredFile.Status.CLEAN)


def found(stored: StoredFile, signature: str = "") -> list:
    return uploads.move(stored, StoredFile.Status.QUARANTINE, signature)