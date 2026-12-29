"""Второй фактор «одноразовый код на рабочую почту» (SPEC-049, ADR-0042).

Код: 6 цифр, 10 минут, одноразовый, один активный на запись, привязан к
ожидающему входу (хеш ключа сессии). В базе — HMAC и Fernet-копия для письма;
работник почты берёт живой код из базы, в очередь и журналы код не попадает.
"""
import hmac
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.models import EmailFactorDevice, EmailOTPCode, UserKind
from apps.integrations.mail import services as mail

from . import audit, crypto, permissions, security_settings, valkey

CODE_DIGITS = 6
CODE_TTL = timedelta(minutes=10)
RESEND_COOLDOWN_SECONDS = 60
RESEND_PER_ACCOUNT_HOUR = 5
RESEND_PER_IP_HOUR = 10
FORBIDDEN_PERMISSIONS = frozenset({
    "accounts.reset_2fa", "accounts.manage", "roles.manage", "settings.security",
})
PURGE_KEEP = timedelta(days=30)


def is_allowed(user, *, row=None) -> bool:
    """Email-фактор доступен сотруднику при включённом переключателе и без прав безопасности."""
    if user is None or getattr(user, "kind", None) != UserKind.EMPLOYEE:
        return False
    if not (row or security_settings.get()).email_otp_enabled:
        return False
    return not permissions.has_any_permission(user, FORBIDDEN_PERMISSIONS)


def device_of(user) -> EmailFactorDevice | None:
    return EmailFactorDevice.objects.filter(user=user, confirmed=True).order_by("-id").first()


def has_confirmed(user) -> bool:
    return EmailFactorDevice.objects.filter(user=user, confirmed=True).exists()


def mask_email(email: str) -> str:
    """Подсказка адреса на странице кода: первая буква, *** и домен."""
    value = (email or "").strip()
    if "@" not in value:
        return "***"
    local, domain = value.split("@", 1)
    return f"{local[:1]}***@{domain}" if local else f"***@{domain}"


_INCR_EXPIRE = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""


def _allow_issue(user, ip: str) -> bool:
    """Лимиты выпуска в Valkey: 60 секунд на повтор, 5/час запись, 10/час IP."""
    conn = valkey.conn()
    if not conn.set(f"emailotp:cooldown:{user.pk}", "1", nx=True, ex=RESEND_COOLDOWN_SECONDS):
        return False
    script = conn.register_script(_INCR_EXPIRE)
    allowed = True
    keys = ((f"emailotp:acct:{user.pk}", RESEND_PER_ACCOUNT_HOUR),
            (f"emailotp:ip:{ip or 'unknown'}", RESEND_PER_IP_HOUR))
    for key, limit in keys:
        count = int(script(keys=[key], args=[3600]))
        if count > limit:
            allowed = False
    return allowed


def clear_cooldown(user) -> None:
    """Сбрасывает 60-секундную паузу повторной отправки (после успешного входа/подтверждения)."""
    valkey.conn().delete(f"emailotp:cooldown:{user.pk}")


def issue(user, *, session_key: str, ip: str = "") -> EmailOTPCode | None:
    """Выпускает новый код (прежний гаснет) и ставит письмо в очередь; None при лимите/запрете."""
    if not session_key or not is_allowed(user):
        return None
    if not _allow_issue(user, ip):
        return None
    now = timezone.now()
    code_value = crypto.new_email_code()
    with transaction.atomic():
        EmailOTPCode.objects.filter(user=user, used_at__isnull=True, revoked_at__isnull=True).update(
            revoked_at=now, code_encrypted="")
        code = EmailOTPCode.objects.create(
            user=user,
            code_hash=crypto.email_code_hash(code_value),
            code_encrypted=crypto.encrypt(code_value),
            session_hash=crypto.sha256_hex(session_key),
            created_at=now,
            expires_at=now + CODE_TTL,
        )
        audit.record("email_otp.code_issued", actor=user, object_type="user", object_id=user.pk,
                     after={"expires_at": code.expires_at.isoformat()}, ip=ip)
        mail.send(
            "login_code", user.email,
            {"full_name": user.full_name, "expires_at": code.expires_at, "minutes": int(CODE_TTL.total_seconds() // 60)},
            related_user=user, retries=mail.login_retries(),
        )
    return code


def current_live(user) -> EmailOTPCode | None:
    """Действующий код записи для работника письма (не использован, не погашен, не истёк)."""
    if user is None:
        return None
    return (EmailOTPCode.objects.filter(
        user=user, used_at__isnull=True, revoked_at__isnull=True, expires_at__gt=timezone.now(),
    ).exclude(code_encrypted="").order_by("-id").first())


def verify(user, code_value: str, *, session_key: str) -> bool:
    """Проверяет код под блокировкой: 6 цифр, HMAC, привязка к сессии, срок, одноразовость."""
    value = "".join(str(code_value or "").split())
    digest = crypto.email_code_hash(value)
    if not digest or not session_key:
        return False
    session_hash = crypto.sha256_hex(session_key)
    now = timezone.now()
    with transaction.atomic():
        code = (EmailOTPCode.objects.select_for_update()
                .filter(user=user, used_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now)
                .order_by("-id").first())
        if (code is None or not hmac.compare_digest(code.code_hash, digest)
                or not hmac.compare_digest(code.session_hash, session_hash)):
            return False
        code.used_at = now
        code.code_encrypted = ""
        code.save(update_fields=["used_at", "code_encrypted"])
        audit.record("email_otp.code_used", actor=user, object_type="user", object_id=user.pk)
    clear_cooldown(user)
    return True


def revoke(user) -> int:
    """Гасит активные коды записи и стирает шифрованную копию."""
    now = timezone.now()
    return (EmailOTPCode.objects.filter(user=user, used_at__isnull=True, revoked_at__isnull=True)
            .update(revoked_at=now, code_encrypted=""))


def delete_factor(user) -> None:
    """Удаляет подтверждённый email-фактор и все его коды (сброс, смена почты, увольнение)."""
    EmailFactorDevice.objects.filter(user=user).delete()
    EmailOTPCode.objects.filter(user=user).delete()


def purge_expired(*, now=None) -> int:
    """Стирает шифрованные копии отработавших кодов и удаляет давно истёкшие записи."""
    now = now or timezone.now()
    touched = (EmailOTPCode.objects
               .filter(Q(expires_at__lte=now) | Q(used_at__isnull=False) | Q(revoked_at__isnull=False))
               .exclude(code_encrypted="").update(code_encrypted=""))
    deleted = EmailOTPCode.objects.filter(expires_at__lt=now - PURGE_KEEP).delete()[0]
    return touched + deleted
