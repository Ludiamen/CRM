"""Событие изменения доступа: сигнал ядра вместо прямых импортов модулей."""
from django.dispatch import Signal

#: Отправляется в транзакции изменения доступа; подписчики действуют до её фиксации.
access_revoked = Signal()


def revocation(user_ids, *, at=None):
    """Сообщить подписчикам об изменении доступа (в транзакции вызывающего)."""
    access_revoked.send(sender=None, user_ids=user_ids, at=at)
