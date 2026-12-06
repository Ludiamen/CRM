"""Задания диска: очистка корзины (SPEC-031)."""
from apps.disk.services import trash


def purge_trash() -> int:
    return trash.purge()