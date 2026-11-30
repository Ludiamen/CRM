"""Событие изменения доступа: точки расширения вместо прямых импортов модулей."""


def revocation(user_ids, *, at=None):
    """Сообщить зарегистрированным модулям об изменении доступа; в транзакции вызывающего."""
    from apps.core import extensions

    for handler in extensions.registered("access_revocation"):
        handler(user_ids, at)
