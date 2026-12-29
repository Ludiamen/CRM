"""Второй фактор записи: единая точка для TOTP, кода на почту и резервных кодов (SPEC-049)."""
from django.db import transaction

from apps.core.models import EmailFactorDevice, EncryptedTOTPDevice
from apps.integrations.mail import services as mail

from . import audit, backup_codes, email_otp, totp


def issue_backup_codes(user, *, actor=None, ip=None) -> list[str]:
    """Выпускает новый набор из 10 открытых кодов, гасит прежний, создаёт и подтверждает `BackupCodeDevice`."""
    return backup_codes.issue(user, actor=actor, ip=ip)


def method(user) -> str | None:
    """Активный способ второго фактора: `totp`, `email` или None (ограниченная сессия)."""
    if totp.has_confirmed(user):
        return "totp"
    if email_otp.has_confirmed(user) and email_otp.is_allowed(user):
        return "email"
    return None


def has_second_factor(user) -> bool:
    """Есть ли у записи подтверждённый доступный второй фактор (иначе — ограниченная сессия)."""
    return method(user) is not None


def confirm_totp(user, code: str, *, ip=None) -> bool:
    """Подтверждает TOTP; при переключении с почты удаляет email-фактор и уведомляет письмом."""
    had_email = email_otp.has_confirmed(user)
    if not totp.confirm_enrollment(user, code, ip=ip):
        return False
    if had_email:
        email_otp.delete_factor(user)
        with transaction.atomic():
            audit.record("second_factor.changed", actor=user, object_type="user", object_id=user.pk,
                         after={"from": "email", "to": "totp"}, ip=ip)
            mail.send("second_factor_changed", user.email,
                      {"full_name": user.full_name, "method": "приложение-генератор кодов"},
                      related_user=user)
    else:
        email_otp.delete_factor(user)
    return True


def confirm_email(user, code: str, *, session_key: str, ip=None) -> bool:
    """Подтверждает код из письма, подключает email-фактор и заменяет им TOTP."""
    if not email_otp.is_allowed(user):
        return False
    had_totp = totp.has_confirmed(user)
    with transaction.atomic():
        if not email_otp.verify(user, code, session_key=session_key):
            return False
        EncryptedTOTPDevice.objects.filter(user=user).delete()
        EmailFactorDevice.objects.filter(user=user).delete()
        EmailFactorDevice.objects.create(user=user, name="email", confirmed=True)
        audit.record("email_otp.enrolled", actor=user, object_type="user", object_id=user.pk,
                     after={"confirmed": True}, ip=ip)
        if had_totp:
            audit.record("second_factor.changed", actor=user, object_type="user", object_id=user.pk,
                         after={"from": "totp", "to": "email"}, ip=ip)
            mail.send("second_factor_changed", user.email,
                      {"full_name": user.full_name, "method": "код на почту"}, related_user=user)
    return True


def verify_code(user, code: str, *, session_key: str | None = None) -> bool:
    return email_otp.verify(user, code, session_key=session_key or "")


def verify_email_code(user, code: str, *, session_key: str) -> bool:
    return email_otp.verify(user, code, session_key=session_key)


def verify_backup_code(user, code: str) -> bool:
    return backup_codes.verify(user, code)
