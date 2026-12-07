"""T-33008: страницы приглашения, обмен кода, пароль и активация гостя (FR-1189, FR-1190)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.collabs.models import CollabInvite, CollabMember
from apps.collabs.services import collabs, invites
from apps.collabs.views import INVITE_SESSION
from apps.core.models import UserKind, UserState
from apps.core.services import crypto
from apps.messenger.models import ChatMember
from tests import factories, support
from tests.support import model

pytestmark = pytest.mark.django_db

JOIN_PASSWORD = "/collab/join/password/"


def _owner():
    return support.make_employee(totp=False)


def _invite(owner, *, email=None, full_name="Внешний Гость"):
    collab = collabs.create(owner, title=f"Коллаба {factories.new_email('title')}")
    invite, code = invites.invite_guest(owner, collab, email=email or factories.new_email("join"),
                                        full_name=full_name)
    return collab, invite, code


def test_join_page_and_exchange_keep_code_out_of_url():
    """FR-1190, NFR-858: страница ссылки открыта, код приходит телом POST и кладётся в сессию номером."""
    _owner_obj = _owner()
    collab, invite, code = _invite(_owner_obj)
    client = support.make_client(ip="198.51.100.211")
    page = client.get("/collab/join/")
    assert page.status_code == 200
    html = page.content.decode()
    assert 'action="/collab/join/exchange/"' in html and "exchange.js" in html
    assert code not in html

    done = client.post("/collab/join/exchange/", {"code": code})
    assert done.status_code == 302 and done["Location"].endswith(JOIN_PASSWORD)
    assert client.session[INVITE_SESSION] == invite.pk
    assert client.get(JOIN_PASSWORD).status_code == 200


def test_password_sets_guest_active_and_joins_collab_and_chat():
    """FR-1189, FR-1190: пароль по политике, `active`, членство и `ChatMember` вместе, затем вход гостя."""
    owner = _owner()
    collab, invite, code = _invite(owner)
    client = support.make_client(ip="198.51.100.212")
    client.post("/collab/join/exchange/", {"code": code})
    guest = invite.user

    short = "Aa1-" + "x" * 7
    bad = client.post(JOIN_PASSWORD, {"password1": short, "password2": short})
    assert bad.status_code == 200 and "12" in bad.content.decode() and "символ" in bad.content.decode()
    guest.refresh_from_db()
    assert guest.state == UserState.INVITED and not guest.has_usable_password()

    mismatch = client.post(JOIN_PASSWORD, {"password1": factories.new_password(),
                                           "password2": factories.new_password()})
    assert mismatch.status_code == 200 and "не совпадают" in mismatch.content.decode()

    password = factories.new_password()
    done = client.post(JOIN_PASSWORD, {"password1": password, "password2": password})
    assert done.status_code == 302 and done["Location"].endswith("/collab/")
    guest.refresh_from_db()
    invite.refresh_from_db()
    assert guest.state == UserState.ACTIVE and guest.kind == UserKind.GUEST
    assert guest.check_password(password)
    assert CollabMember.objects.get(collab=collab, user=guest).role == CollabMember.Role.MEMBER
    chat_member = ChatMember.objects.get(chat=collab.chat, user=guest)
    assert chat_member.left_at is None and chat_member.is_creator is False
    assert invite.used_at is not None and invite.code_encrypted == ""
    assert client.session["_auth_user_id"] == str(guest.pk)
    assert model("core.UserSession").objects.filter(user=guest).exists()
    assert client.get("/collab/").status_code == 200


def test_access_denied_for_employee_invitation_and_bad_links_are_indistinguishable():
    """FR-1190, NFR-864: почта сотрудника, просроченная, использованная и отозванная ссылки — один отказ."""
    owner = _owner()
    employee = support.make_employee(totp=False)
    collab = collabs.create(owner, title="Сотруднику нельзя")
    employee_code = factories.new_password()
    CollabInvite.objects.create(
        collab=collab, email=employee.email, user=employee, invited_by=owner,
        token_hash=crypto.link_token_hash(employee_code), code_encrypted=crypto.encrypt(employee_code),
        expires_at=timezone.now() + timedelta(days=7))
    client = support.make_client(ip="198.51.100.213")
    employee_link = client.post("/collab/join/exchange/", {"code": employee_code})

    _, expired, expired_code = _invite(owner)
    CollabInvite.objects.filter(pk=expired.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    expired_resp = client.post("/collab/join/exchange/", {"code": expired_code})

    _, used, used_code = _invite(owner)
    CollabInvite.objects.filter(pk=used.pk).update(used_at=timezone.now())
    used_resp = client.post("/collab/join/exchange/", {"code": used_code})

    _, revoked, revoked_code = _invite(owner)
    invites.revoke(owner, revoked)
    revoked_resp = client.post("/collab/join/exchange/", {"code": revoked_code})

    unknown = client.post("/collab/join/exchange/", {"code": factories.new_password()})
    assert employee_link.status_code == expired_resp.status_code == 200
    assert support.same_failure(employee_link, expired_resp, used_resp, revoked_resp, unknown)


def test_password_page_without_live_invite_returns_landing():
    """FR-1190: без живого приглашения страница пароля возвращает к ссылке."""
    client = support.make_client(ip="198.51.100.214")
    assert client.get(JOIN_PASSWORD).status_code == 200
    assert "Откройте ссылку" in client.get(JOIN_PASSWORD).content.decode()


def test_accept_rolls_back_on_membership_failure(monkeypatch):
    """NFR-865: сбой при создании состава не оставляет активного гостя и использованной ссылки."""
    owner = _owner()
    collab, invite, code = _invite(owner)
    client = support.make_client(ip="198.51.100.215")
    client.post("/collab/join/exchange/", {"code": code})

    def boom(*args, **kwargs):
        raise RuntimeError("чат недоступен")

    monkeypatch.setattr("apps.collabs.services.invites._attach", boom)
    password = factories.new_password()
    with pytest.raises(RuntimeError):
        client.post(JOIN_PASSWORD, {"password1": password, "password2": password})
    invite.user.refresh_from_db()
    invite.refresh_from_db()
    assert invite.user.state == UserState.INVITED
    assert not invite.user.check_password(password)
    assert invite.used_at is None and invite.code_encrypted
    assert not CollabMember.objects.filter(collab=collab, user=invite.user).exists()
    assert not ChatMember.objects.filter(chat=collab.chat, user=invite.user).exists()