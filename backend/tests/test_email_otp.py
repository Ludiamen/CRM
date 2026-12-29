"""Срез 049: второй фактор «код на почту» и выбор TOTP/email (FR-1327…1335, NFR-916…919)."""
import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from tests import factories, support
from tests.support import model
from tests.support_mail import deliver, mail_jobs

pytestmark = pytest.mark.django_db


def email_user(**extra):
    return support.make_employee(totp=False, **extra)


def email_factor(user):
    return model("core.EmailFactorDevice").objects.create(user=user, name="email", confirmed=True)


def code_value(user):
    from apps.core.services import crypto, email_otp

    code = email_otp.current_live(user)
    assert code is not None
    return crypto.decrypt(code.code_encrypted).decode()


def issue_code(user, session_key="test-session", ip="198.51.100.10"):
    from apps.core.services import email_otp

    return email_otp.issue(user, session_key=session_key, ip=ip)


def test_issue_stores_hmac_and_fernet_and_keeps_code_out_of_queue(django_capture_on_commit_callbacks):
    """FR-1327, FR-1331, NFR-916: в базе HMAC+шифр, в job.meta/теме/очереди кода нет; TTL 10 минут."""
    from apps.core.services import crypto, email_otp

    user = email_user()
    with django_capture_on_commit_callbacks(execute=True):
        code = issue_code(user, session_key="s1")
    assert code is not None
    raw = support.fernet().decrypt(code.code_encrypted.encode()).decode()
    assert re.fullmatch(r"\d{6}", raw)
    assert code.code_hash == crypto.email_code_hash(raw)
    assert code.expires_at - code.created_at == timedelta(minutes=10)
    stored = str(list(model("core.EmailOTPCode").objects.filter(user=user).values()))
    assert raw not in stored and code.code_hash in stored
    message = support.mails(to=user.email, template="login_code").get()
    assert message.status == "queued" and raw not in message.subject and raw not in message.last_error
    jobs = mail_jobs()
    assert len(jobs) == 1
    assert jobs[0].args == (message.pk,) and jobs[0].kwargs == {}
    assert raw not in repr(jobs[0].__dict__)
    assert jobs[0].retries_left == 2 and list(jobs[0].retry_intervals) == [10, 20]
    assert "email_otp.code_issued" in support.audit_actions(object_id=str(user.pk))


def test_code_is_single_use_bound_to_session_and_expires(clock):
    """FR-1327, NFR-916: одноразовый, привязан к сессии, срок 10 минут."""
    from apps.core.services import email_otp

    user = email_user()
    raw = support.fernet().decrypt(issue_code(user, session_key="s1").code_encrypted.encode()).decode()
    assert email_otp.verify(user, raw, session_key="other") is False
    assert email_otp.verify(user, raw, session_key="s1") is True
    assert email_otp.verify(user, raw, session_key="s1") is False, "повторный код не действует"
    second = email_user()
    raw2 = support.fernet().decrypt(issue_code(second, session_key="s2").code_encrypted.encode()).decode()
    clock.advance(minutes=11)
    assert email_otp.verify(second, raw2, session_key="s2") is False, "просроченный код не действует"


def test_resend_cooldown_revokes_previous_and_account_limit():
    """FR-1330: 60 секунд между отправками, новый код гасит прежний, не больше 5 в час на запись."""
    from apps.core.services import email_otp

    user = email_user()
    first = issue_code(user, ip="198.51.100.11")
    raw1 = support.fernet().decrypt(first.code_encrypted.encode()).decode()
    assert issue_code(user, ip="198.51.100.11") is None, "повтор раньше 60 секунд"
    support.valkey().delete(f"emailotp:cooldown:{user.pk}")
    second = issue_code(user, ip="198.51.100.11")
    assert second is not None and second.pk != first.pk
    first.refresh_from_db()
    assert first.revoked_at is not None and not first.code_encrypted
    assert email_otp.verify(user, raw1, session_key="test-session") is False
    for _ in range(3):
        support.valkey().delete(f"emailotp:cooldown:{user.pk}")
        assert issue_code(user, ip="198.51.100.11") is not None
    support.valkey().delete(f"emailotp:cooldown:{user.pk}")
    assert issue_code(user, ip="198.51.100.11") is None, "шестой код за час запрещён"


def test_successful_verify_clears_resend_cooldown():
    """FR-1330: после успешного входа новый код можно запросить без ожидания 60 секунд."""
    from apps.core.services import email_otp

    user = email_user()
    code = issue_code(user, session_key="s1", ip="198.51.100.19")
    raw = support.fernet().decrypt(code.code_encrypted.encode()).decode()
    assert email_otp.verify(user, raw, session_key="s1") is True
    again = issue_code(user, session_key="s1", ip="198.51.100.19")
    assert again is not None and again.pk != code.pk


def test_ip_hour_limit():
    """FR-1330: не больше 10 выпусков в час с одного IP."""
    from apps.core.services import email_otp

    ip = "198.51.100.12"
    issued = 0
    for n in range(3):
        user = email_user()
        for _ in range(4):
            support.valkey().delete(f"emailotp:cooldown:{user.pk}")
            if issue_code(user, session_key=f"s{n}", ip=ip) is not None:
                issued += 1
    assert issued == 10


@pytest.mark.parametrize("permission", ["accounts.reset_2fa", "accounts.manage", "roles.manage", "settings.security"])
def test_security_permissions_forbid_email_factor(permission):
    """FR-1332: держателям прав безопасности email-фактор недоступен и не считается вторым фактором."""
    from apps.core.services import email_otp, second_factor

    user = support.make_with_permissions(permission, totp=False)
    assert email_otp.is_allowed(user) is False
    assert issue_code(user) is None
    email_factor(user)
    assert second_factor.method(user) is None


def test_global_toggle_and_method_precedence():
    """FR-1332, FR-1335: глобальный переключатель по умолчанию включён; выключение убирает email-фактор."""
    from apps.core.services import email_otp, second_factor

    user = email_user()
    email_factor(user)
    assert email_otp.is_allowed(user) is True
    assert second_factor.method(user) == "email"
    support.set_security(email_otp_enabled=False)
    assert email_otp.is_allowed(user) is False
    assert second_factor.method(user) is None
    support.set_security(email_otp_enabled=True)
    assert second_factor.method(user) == "email"


def test_confirm_email_replaces_totp_and_notifies():
    """FR-1328, FR-1333: подтверждение почты заменяет TOTP, пишет аудит и письмо о смене способа."""
    from apps.core.services import email_otp, second_factor

    user = support.make_employee()  # подтверждённый TOTP
    code = issue_code(user, session_key="s1")
    raw = support.fernet().decrypt(code.code_encrypted.encode()).decode()
    assert second_factor.confirm_email(user, raw, session_key="s1", ip="198.51.100.13") is True
    assert not model("core.EncryptedTOTPDevice").objects.filter(user=user).exists()
    assert model("core.EmailFactorDevice").objects.filter(user=user, confirmed=True).exists()
    code.refresh_from_db()
    assert code.used_at is not None and not code.code_encrypted
    assert support.mails(to=user.email, template="second_factor_changed").count() == 1
    actions = support.audit_actions(object_id=str(user.pk))
    assert {"email_otp.enrolled", "second_factor.changed"} <= set(actions)


def test_confirm_email_initial_has_no_change_notification():
    """FR-1328: первичное подключение почты не шлёт уведомление о смене."""
    from apps.core.services import second_factor

    user = email_user()
    code = issue_code(user, session_key="s1")
    raw = support.fernet().decrypt(code.code_encrypted.encode()).decode()
    assert second_factor.confirm_email(user, raw, session_key="s1") is True
    assert not support.mails(to=user.email, template="second_factor_changed").exists()


def test_confirm_totp_replaces_email():
    """FR-1328, FR-1333: подтверждение TOTP удаляет email-фактор и его коды, шлёт уведомление."""
    from apps.core.services import second_factor, totp

    user = email_user()
    email_factor(user)
    code = issue_code(user, session_key="s1")
    device = totp.begin_enrollment(user)
    assert device.user_id == user.pk
    totp_code = factories.totp_code(support.pending_device_key(user))
    assert second_factor.confirm_totp(user, totp_code, ip="198.51.100.14") is True
    assert not model("core.EmailFactorDevice").objects.filter(user=user).exists()
    assert not model("core.EmailOTPCode").objects.filter(user=user).exists()
    assert model("core.EncryptedTOTPDevice").objects.filter(user=user, confirmed=True).exists()
    assert support.mails(to=user.email, template="second_factor_changed").count() == 1
    assert "second_factor.changed" in support.audit_actions(object_id=str(user.pk))


def test_mail_delivers_login_code_and_stale_code_fails_without_retry(mailpit, django_capture_on_commit_callbacks):
    """FR-1331, NFR-918: письмо с кодом доставляется; погашенный код не отправляется и не повторяется."""
    from apps.core.services import email_otp

    user = email_user()
    with django_capture_on_commit_callbacks(execute=True):
        issue_code(user, session_key="s1", ip="198.51.100.15")
    raw = code_value(user)
    deliver()
    letter = mailpit.wait_for(user.email)
    assert raw in letter["Text"]
    assert "портал" in (letter["Text"] + letter["Subject"]).lower()
    stored = " ".join(f"{m.to} {m.template} {m.subject} {m.last_error}" for m in model("mail.MailMessage").objects.all())
    assert raw not in stored
    mailpit.clear()
    stale = email_user()
    with django_capture_on_commit_callbacks(execute=True):
        issue_code(stale, session_key="s2", ip="198.51.100.16")
    email_otp.revoke(stale)
    deliver()
    message = support.mails(to=stale.email, template="login_code").get()
    assert message.status == "failed" and "недействителен" in message.last_error
    assert message.attempts == 1, "письмо с мёртвым кодом не повторяется"
    assert mailpit.messages() == []


def test_rotate_field_keys_and_purge_expired():
    """FR-1331: шифрованная копия перешифровывается, просроченная очищается."""
    from cryptography.fernet import Fernet

    from apps.core.services import crypto, email_otp

    user = email_user()
    code = issue_code(user, session_key="s1", ip="198.51.100.17")
    raw = crypto.decrypt(code.code_encrypted).decode()
    new_key = Fernet.generate_key().decode()
    with override_settings(FIELD_ENCRYPTION_KEYS=[new_key, *settings.FIELD_ENCRYPTION_KEYS]):
        call_command("rotate_field_keys")
        code.refresh_from_db()
        assert crypto.decrypt(code.code_encrypted).decode() == raw
    model("core.EmailOTPCode").objects.filter(pk=code.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    email_otp.purge_expired()
    code.refresh_from_db()
    assert code.code_encrypted == ""


def test_login_email_code_flow_and_history(django_capture_on_commit_callbacks):
    """FR-1327…1329, FR-1334: подключение почты, вход по коду, ошибка кода, история и аудит."""
    from apps.core.services import email_otp

    user = email_user()
    client = support.make_client(ip="198.51.100.70")
    assert support.post_password(client, user)["Location"].endswith("/me/security/totp/")
    page = client.get("/me/security/email-code/").content.decode()
    assert "Отправить код на почту" in page
    with django_capture_on_commit_callbacks(execute=True):
        done = client.post("/me/security/email-code/", {"action": "send"})
    assert done.status_code == 302 and "sent=1" in done["Location"]
    assert support.mails(to=user.email, template="login_code").count() == 1
    raw = code_value(user)
    done = client.post("/me/security/email-code/", {"action": "confirm", "code": raw})
    assert done.status_code == 302 and done["Location"].endswith("/me/security/backup-codes/")
    assert model("core.EmailFactorDevice").objects.filter(user=user, confirmed=True).exists()
    assert not model("core.EncryptedTOTPDevice").objects.filter(user=user).exists()
    assert client.get("/me/security/backup-codes/").status_code == 200
    assert client.post("/me/security/backup-codes/", {"confirm": "1"}).status_code == 302
    assert client.get("/me/").status_code == 200
    assert email_otp.has_confirmed(user)
    assert client.post("/logout/").status_code == 302

    again = support.make_client(ip="198.51.100.71")
    with django_capture_on_commit_callbacks(execute=True):
        first = support.post_password(again, user)
    assert first.status_code == 302 and first["Location"].endswith("/login/code/")
    html = again.get("/login/code/").content.decode()
    assert "Код из письма" in html and "/login/code/resend/" in html
    raw = code_value(user)
    wrong = "000000" if raw != "000000" else "111111"
    bad = again.post("/login/code/", {"code": wrong})
    assert bad.status_code == 200 and "не подошёл" in bad.content.decode()
    assert model("core.LoginAttempt").objects.filter(user=user, result="bad_code").exists()
    done = again.post("/login/code/", {"code": raw})
    assert done.status_code == 302 and again.get("/me/").status_code == 200
    assert model("core.LoginAttempt").objects.filter(user=user, result="email_code").exists()
    assert model("core.AuditEvent").objects.filter(
        action="login.success", object_id=str(user.pk), after__via="email").exists()


def test_resend_from_code_page_respects_cooldown_and_revokes_old_code():
    """FR-1330: повтор с страницы кода гасит прежний код и уважает 60-секундную паузу."""
    from apps.core.services import email_otp

    user = email_user()
    email_factor(user)
    client = support.make_client(ip="198.51.100.72")
    assert support.post_password(client, user).status_code == 302
    old = code_value(user)
    done = client.post("/login/code/resend/")
    assert done.status_code == 302 and done["Location"].endswith("/login/code/")
    assert support.mails(to=user.email, template="login_code").count() == 1, "раньше 60 секунд письмо не ушло"
    support.valkey().delete(f"emailotp:cooldown:{user.pk}")
    done = client.post("/login/code/resend/")
    assert done.status_code == 302
    assert support.mails(to=user.email, template="login_code").count() == 2
    new = code_value(user)
    assert new != old
    assert client.post("/login/code/", {"code": old}).status_code == 200
    assert client.post("/login/code/", {"code": new}).status_code == 302
    assert email_otp.has_confirmed(user)


def test_activation_wizard_email_factor_path():
    """FR-1328, FR-1333: мастер активации даёт выбрать код на почту и завершает активацию."""
    user = support.make_employee(state="invited", totp=False, roles=[support.role_by_name(support.STAFF_ROLE)])
    link, code = factories.make_link(user, "activation")
    client = support.make_client(ip="198.51.100.73")
    assert client.post("/activate/exchange/", {"code": code}).status_code == 302
    assert client.post("/activate/profile/", {"phone": "+7 900 000-00-01", "contacts": ""}).status_code == 302
    password = factories.new_password()
    assert client.post("/activate/password/", {"password1": password, "password2": password}).status_code == 302
    assert "/activate/email/" in client.get("/activate/totp/").content.decode()
    assert "Отправить код на почту" in client.get("/activate/email/").content.decode()
    assert client.post("/activate/email/", {"action": "send"}).status_code == 302
    raw = code_value(user)
    done = client.post("/activate/email/", {"action": "confirm", "code": raw})
    assert done.status_code == 302 and done["Location"].endswith("/activate/codes/")
    assert client.get("/activate/codes/").status_code == 200
    assert client.post("/activate/codes/", {"confirm": "1"}).status_code == 302
    user.refresh_from_db()
    assert user.state == "active" and user.activated_at is not None
    assert model("core.EmailFactorDevice").objects.filter(user=user, confirmed=True).exists()
    assert not model("core.EncryptedTOTPDevice").objects.filter(user=user).exists()
    assert not support.mails(to=user.email, template="second_factor_changed").exists()
    assert {"user.activated", "email_otp.enrolled"} <= set(support.audit_actions(object_id=str(user.pk)))


def test_switch_factor_in_security_page():
    """FR-1328, FR-1333: переключение TOTP → почта и обратно в «Безопасности»."""
    user = support.make_employee()
    from apps.core.services.second_factor import issue_backup_codes

    issue_backup_codes(user)
    client = support.logged_in(user)
    html = client.get("/me/security/").content.decode()
    assert "/me/security/email-code/" in html and "/me/security/totp/" in html
    assert client.post("/me/security/email-code/", {"action": "send"}).status_code == 302
    raw = code_value(user)
    done = client.post("/me/security/email-code/", {"action": "confirm", "code": raw})
    assert done.status_code == 302 and done["Location"].endswith("/me/security/")
    assert not model("core.EncryptedTOTPDevice").objects.filter(user=user).exists()
    assert model("core.EmailFactorDevice").objects.filter(user=user, confirmed=True).exists()
    assert support.mails(to=user.email, template="second_factor_changed").count() == 1
    assert "/me/security/totp/" in client.get("/me/security/").content.decode()


def test_security_permission_gained_blocks_email_on_next_login():
    """FR-1332: при появлении права безопасности следующий вход требует TOTP, email-код недоступен."""
    user = email_user()
    email_factor(user)
    role = factories.make_role(permissions=("settings.security",))
    user.roles.add(role)
    client = support.make_client(ip="198.51.100.74")
    done = support.post_password(client, user)
    assert done.status_code == 302 and done["Location"].endswith("/me/security/totp/")
    assert client.get("/me/").status_code == 302
    page = client.get("/me/security/email-code/").content.decode()
    assert "недоступен" in page
    assert client.post("/me/security/email-code/", {"action": "send"}).status_code == 200
    assert not support.mails(to=user.email, template="login_code").exists()


def test_wrong_code_at_email_enrollment_counts_failure_and_toggle_blocks_login():
    """FR-1329, FR-1332: неверный код при подключении — неудача; выключенный переключатель уводит на TOTP."""
    from apps.core.services import email_otp

    user = email_user()
    client = support.make_client(ip="198.51.100.81")
    assert support.post_password(client, user)["Location"].endswith("/me/security/totp/")
    assert client.post("/me/security/email-code/", {"action": "confirm", "code": "000000"}).status_code == 200
    assert support.valkey_int(f"fail:acct:{user.pk}") == 1
    assert not model("core.EmailFactorDevice").objects.filter(user=user).exists()

    other = email_user()
    email_factor(other)
    support.set_security(email_otp_enabled=False)
    fresh = support.make_client(ip="198.51.100.82")
    done = support.post_password(fresh, other)
    assert done.status_code == 302 and done["Location"].endswith("/me/security/totp/")
    assert email_otp.has_confirmed(other)
    support.set_security(email_otp_enabled=True)


def test_settings_toggle_email_factor_and_audit():
    """FR-1332: переключатель в настройках безопасности по умолчанию включён, меняется и пишется в журнал."""
    admin = support.logged_in(support.make_with_permissions("settings.security"), ip="198.51.100.75")
    assert 'name="email_otp_enabled"' in admin.get("/settings/security/").content.decode()
    assert model("core.SecuritySettings").objects.get().email_otp_enabled is True
    assert support.post_security_settings(admin, email_otp_enabled=False).status_code == 302
    row = model("core.SecuritySettings").objects.get()
    assert row.email_otp_enabled is False
    event = model("core.AuditEvent").objects.filter(action="security_settings.updated").order_by("-id").first()
    assert event.after["email_otp_enabled"] is False
    assert support.post_security_settings(admin, email_otp_enabled=True).status_code == 302
    assert model("core.SecuritySettings").objects.get().email_otp_enabled is True


def test_reset_email_change_and_password_change_clear_email_factor():
    """FR-1333: сброс, смена почты и смена пароля чистят email-фактор/активные коды."""
    from apps.core.services import accounts, email_otp

    admin = support.make_admin()
    user = email_user()
    email_factor(user)
    code = issue_code(user, ip="198.51.100.76")
    accounts.reset_second_factor(user, actor=admin)
    assert not model("core.EmailFactorDevice").objects.filter(user=user).exists()
    assert not model("core.EmailOTPCode").objects.filter(user=user).exists()
    assert support.mails(to=user.email, template="second_factor_reset").count() == 1
    event = model("core.AuditEvent").objects.filter(action="totp.reset", object_id=str(user.pk)).get()
    assert event.before["email_factor"] is True and event.after["email_factor"] is False

    other = email_user()
    email_factor(other)
    issue_code(other, ip="198.51.100.77")
    new_email = factories.new_email("changed")
    accounts.update_profile(other, actor=admin, email=new_email, full_name=other.full_name, position="Инженер")
    other.refresh_from_db()
    assert other.email == new_email and not email_otp.has_confirmed(other)
    assert not model("core.EmailOTPCode").objects.filter(user=other).exists()

    changer = support.make_employee()
    issue_code(changer, ip="198.51.100.78")
    client = support.logged_in(changer, ip="198.51.100.79")
    new = factories.new_password()
    done = client.post("/me/security/password/", {"current_password": changer.test_password,
                                                   "password1": new, "password2": new})
    assert done.status_code == 302
    code = model("core.EmailOTPCode").objects.filter(user=changer).order_by("-id").first()
    assert code is not None and code.revoked_at is not None and not code.code_encrypted


def test_dismiss_clears_email_factor_and_active_codes():
    """FR-1333: увольнение удаляет email-фактор и активные коды."""
    from apps.core.services import accounts

    admin = support.make_admin()
    user = email_user()
    email_factor(user)
    issue_code(user, ip="198.51.100.80")
    accounts.dismiss(user, actor=admin)
    assert not model("core.EmailFactorDevice").objects.filter(user=user).exists()
    assert not model("core.EmailOTPCode").objects.filter(user=user).exists()
