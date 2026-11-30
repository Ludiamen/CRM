"""События изменения доступа: сигналы ядра вместо прямых импортов модулей."""
from django.dispatch import Signal

#: Отправляется до изменения строк доступа: подписчик берёт исключительную блокировку.
access_changing = Signal()
#: Отправляется в транзакции изменения доступа; подписчики действуют до её фиксации.
access_revoked = Signal()


def changing():
    """Сообщить до строк внешней операции: подписчик захватывает ключ доступа."""
    access_changing.send(sender=None)


def revocation(user_ids, *, at=None):
    """Сообщить подписчикам об изменении доступа (в транзакции вызывающего)."""
    access_revoked.send(sender=None, user_ids=user_ids, at=at)
