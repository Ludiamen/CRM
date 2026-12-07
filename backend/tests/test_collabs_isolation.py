"""T-33010: изоляция гостя на сервере, порядок middleware и сессия (FR-1192, NFR-857, NFR-859)."""
import pytest
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.core.models import UserKind
from apps.core.services import sessions
from apps.messenger.models import ChatMember
from tests import factories, support
from tests.support import model

pytestmark = pytest.mark.django_db


def _guest_client():
    owner = support.make_employee(totp=False)
    guest = support.make_employee(totp=False, kind=UserKind.GUEST, activated_at=timezone.now())
    collab = collabs.create(owner, title=f"Изоляция {factories.new_email('iso')}")
    CollabMember.objects.create(collab=collab, user=guest, role=CollabMember.Role.MEMBER)
    ChatMember.objects.create(chat=collab.chat, user=guest, joined_at=timezone.now())
    client = support.make_client(ip="198.51.100.241")
    done = client.post("/collab/login/", {"email": guest.email, "password": guest.test_password})
    assert done.status_code == 302
    return client, guest, collab


def test_guest_sees_only_collab_and_health():
    """FR-1192, NFR-857: вне `/collab/…`, статики и здоровья — 404, без перечня разделов."""
    client, _guest, _collab = _guest_client()
    assert client.get("/collab/").status_code == 200
    assert client.get("/health/").status_code == 200
    assert client.get("/collab/join/").status_code == 200
    allowed_redirect = client.get("/collab/login/")
    assert allowed_redirect.status_code == 302 and allowed_redirect["Location"].endswith("/collab/")

    for path in ("/", "/me/", "/staff/", "/search/", "/feed/", "/notify/", "/tasks/", "/disk/",
                 "/messenger/", "/roles/", "/audit/", "/settings/security/", "/logout/"):
        got = client.get(path)
        assert got.status_code == 404, f"{path}: {got.status_code}"
        assert "Не найдено" in got.content.decode()
    assert client.post("/staff/new/", {"email": factories.new_email()}).status_code == 404
    assert client.get(f"/collab/../staff/").status_code != 200
    assert client.get("/collab/%2e%2e/staff/").status_code != 200
    assert client.get("/collabX/staff/").status_code == 404


def test_employee_is_not_isolated():
    """FR-1192: сотрудник по-прежнему видит портал; middleware не трогает его."""
    employee = support.make_employee(activated_at=timezone.now())
    client = support.logged_in(employee, ip="198.51.100.242")
    assert client.get("/me/").status_code == 200
    _guest_client_obj, _guest, _collab = _guest_client()
    assert _guest_client_obj.get("/me/").status_code == 404


def test_closed_session_does_not_open_guest_pages():
    """FR-1192: закрытая извне сессия гостя не даёт доступа даже к `/collab/`."""
    client, guest, _collab = _guest_client()
    model("core.UserSession").objects.filter(user=guest).delete()
    got = client.get("/collab/")
    assert got.status_code == 302 and "/login/" in got["Location"]
    assert client.session.get("_auth_user_id") is None


def test_limited_flag_does_not_restrict_guest():
    """NFR-859: ограниченный режим сотрудника к гостю не применяется (гость и так только в коллабе)."""
    client, _guest, _collab = _guest_client()
    request_session = client.session
    request_session[sessions.LIMITED_KEY] = True
    request_session.save()
    assert client.get("/collab/").status_code == 200


def test_guest_path_with_encoded_traversal_stays_closed():
    """NFR-857: подмена адреса не открывает чужие разделы."""
    client, _guest, _collab = _guest_client()
    for path in ("/collab/%2f..%2fstaff/", "/collab/%252e%252e/staff/", "/COLLAB/", "/../collab/"):
        assert client.get(path).status_code != 200, path