"""Точки расширения обратной связи."""
from apps.feedback.services import files


def file_purposes():
    return files.file_purposes()
