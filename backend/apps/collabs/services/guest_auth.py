"""Вход гостя коллабы (SPEC-033, T-33009, FR-1191, NFR-859).

Почта и пароль проверяются общей службой входа: блокировки записи и адреса,
история попыток и журнал — как у сотрудников. Войти может только активный
гость; сотрудник на этой форме и гость на обычном `/login/` получают один и
тот же отказ. TOTP не запрашивается, сессия живёт 8 часов.
"""
from apps.core.models import UserKind, UserState
from apps.core.services import login, passwords


def authenticate(email: str, password: str, *, ip: str, user_agent: str = ""):
    """Активный гость по почте и паролю или `None` (причина наружу не раскрывается)."""
    step = login.check_password(email, password, ip=ip, user_agent=user_agent)
    if not step.ok:
        return None
    user = step.user
    if user.kind != UserKind.GUEST or user.state != UserState.ACTIVE:
        login.refuse_wrong_kind(user, ip=ip, user_agent=user_agent, form="guest")
        return None
    return user


def sign_in(request, email: str, password: str, *, ip: str, user_agent: str = ""):
    """Проверка и открытие гостевой сессии; `None`, если вход отклонён."""
    user = authenticate(email, password, ip=ip, user_agent=user_agent)
    if user is None:
        return None
    login.complete_guest(request, user, ip=ip, user_agent=user_agent)
    return user


def set_password(user, password: str) -> None:
    """Пароль по политике портала (гость задаёт его только по ссылке-приглашению)."""
    passwords.set_initial_password(user, password)


def logout(request, *, ip=None) -> None:
    login.logout(request, ip=ip)