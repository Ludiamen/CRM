"""T-33009: вход гостя, сессия 8 часов, блокировки и общий отказ (FR-1191, NFR-859)."""
from datetime import timedelta

import pytest
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.core.models import LoginAttempt, UserKind, UserState
from apps.core.services import lockout, sessions
from apps.messenger.models import ChatMember
from tests import factories, support
from tests.support import model

pytestmark = pytest.mark.django_db


def _guest_member(*, state=UserState.ACTIVE, activated_at=None):
    owner = support.make_employee(totp=False)
    guest = support.make_employee(totp=False, kind=UserKind.GUEST, state=state,
                                  activated_at=activated_at or timezone.now())
    collab = collabs.create(owner, title=f"Вход {factories.new_email('login')}")
    CollabMember.objects.create(collab=collab, user=guest, role=CollabMember.Role.MEMBER)
    ChatMember.objects.create(chat=collab.chat, user=guest, joined_at=timezone.now())
    return owner, collab, guest


def _login(client, guest, password=None):
    return client.post("/collab/login/", {"email": guest.email,
                                          "password": password or guest.test_password})


def test_guest_login_without_totp_and_eight_hour_session():
    """FR-1191: почта и пароль открывают гостевую сессию, TOTP не запрашивается, срок 8 часов."""
    _, _, guest = _guest_member()
    client = support.make_client(ip="198.51.100.221")
    done = _login(client, guest)
    assert done.status_code == 302 and done["Location"].endswith("/collab/")
    assert client.session["_auth_user_id"] == str(guest.pk)
    assert not model("core.EncryptedTOTPDevice").objects.filter(user=guest).exists()
    assert client.session.get(sessions.LIMITED_KEY) in (None, False)
    expires = parse_datetime(client.session[sessions.GUEST_EXPIRES_KEY])
    assert timedelta(hours=7, minutes=59) < expires - timezone.now() <= timedelta(hours=8)
    assert model("core.UserSession").objects.filter(user=guest).exists()
    assert LoginAttempt.objects.filter(user=guest, result="success").exists()
    assert support.audit_actions(object_id=str(guest.pk)).count("collab.guest_login") == 1
    assert client.get("/collab/").status_code == 200


def test_wrong_password_common_failure_and_lockout():
    """FR-1191, NFR-859: неверный пароль — общий отказ; серия неудач блокирует запись, как у сотрудников."""
    _, _, guest = _guest_member()
    client = support.make_client(ip="198.51.100.222")
    bad = _login(client, guest, factories.new_password())
    assert bad.status_code == 200 and "Не удалось войти" in bad.content.decode()
    assert client.session.get("_auth_user_id") is None
    assert LoginAttempt.objects.filter(user=guest, result="bad_password").exists()

    for _ in range(4):
        _login(client, guest, factories.new_password())
    locked = _login(client, guest)
    assert locked.status_code == 200 and "Не удалось войти" in locked.content.decode()
    assert client.session.get("_auth_user_id") is None
    assert lockout.is_account_locked(str(guest.pk))
    lockout.unlock_account(str(guest.pk))


def test_employee_on_guest_form_and_guest_on_employee_form_are_refused():
    """FR-1191: сотрудник на гостевой форме и гость на `/login/` получают общий отказ."""
    _, _, guest = _guest_member()
    employee = support.make_employee()

    guest_client = support.make_client(ip="198.51.100.223")
    employee_try = _login(guest_client, employee)
    wrong_guest = _login(support.make_client(ip="198.51.100.224"), guest, factories.new_password())
    assert employee_try.status_code == 200
    assert support.same_failure(employee_try, wrong_guest)
    assert employee_try.wsgi_request.user.is_anonymous

    employee_client = support.make_client(ip="198.51.100.225")
    guest_try = support.post_password(employee_client, guest)
    assert guest_try.status_code == 200 and "Не удалось войти" in guest_try.content.decode()
    assert employee_client.session.get("_auth_user_id") is None
    assert employee_client.session.get("limited") is None
    assert not model("core.UserSession").objects.filter(user=guest).exists()


def test_blocked_guest_cannot_login():
    """FR-1191: заблокированный гость получает тот же отказ."""
    _, _, guest = _guest_member(state=UserState.BLOCKED)
    client = support.make_client(ip="198.51.100.226")
    done = _login(client, guest)
    assert done.status_code == 200 and "Не удалось войти" in done.content.decode()
    assert client.session.get("_auth_user_id") is None
    assert LoginAttempt.objects.filter(user=guest, result="locked").exists()


def test_guest_logout_closes_session():
    """FR-1191, FR-1197: выход гостя через `/collab/logout/` гасит сессию."""
    _, _, guest = _guest_member()
    client = support.make_client(ip="198.51.100.227")
    _login(client, guest)
    done = client.post("/collab/logout/")
    assert done.status_code == 302 and done["Location"].endswith("/collab/login/")
    assert client.session.get("_auth_user_id") is None
    assert not model("core.UserSession").objects.filter(user=guest).exists()
    assert client.get("/collab/login/").status_code == 200


def test_absolute_expiry_and_idle_close_guest_session():
    """FR-1191: восемь часов и бездействие закрывают сессию гостя, возвращая на гостевой вход."""
    _, _, guest = _guest_member()
    client = support.make_client(ip="198.51.100.228")
    _login(client, guest)
    request_session = client.session
    request_session[sessions.GUEST_EXPIRES_KEY] = (timezone.now() - timedelta(minutes=1)).isoformat()
    request_session.save()
    expired = client.get("/collab/")
    assert expired.status_code == 302 and "/collab/login/" in expired["Location"] and "expired=1" in expired["Location"]
    assert not model("core.UserSession").objects.filter(user=guest).exists()

    client = support.make_client(ip="198.51.100.229")
    _login(client, guest)
    model("core.UserSession").objects.filter(user=guest).update(
        last_activity=timezone.now() - timedelta(days=2))
    idle = client.get("/collab/")
    assert idle.status_code == 302 and "/collab/login/" in idle["Location"] and "idle=1" in idle["Location"]


def test_guest_ignores_password_age_while_employee_keeps_it():
    """T-33010, FR-1191: срок пароля сотрудника к гостю не применяется."""
    old = timezone.now() - timedelta(days=10)
    _, _, guest = _guest_member(activated_at=old)
    support.set_security(password_max_age_days=1)
    client = support.make_client(ip="198.51.100.230")
    _login(client, guest)
    assert client.get("/collab/").status_code == 200, "гостю не нужен экран смены пароля сотрудника"

    employee = support.make_employee()
    model("core.User").objects.filter(pk=employee.pk).update(activated_at=old)
    employee_client = support.logged_in(employee, ip="198.51.100.231")
    redirected = employee_client.get("/me/")
    assert redirected.status_code == 302 and redirected["Location"].endswith("/me/security/password/")