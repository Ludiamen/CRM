"""T-33014: чат коллабы — история, отправка, удаление своего и непрочитанное (FR-1193, NFR-860)."""
import pytest
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs, pages
from apps.core.models import UserState
from apps.messenger.models import ChatMember, Message
from tests import support

pytestmark = pytest.mark.django_db


def _employee():
    return support.make_employee(totp=False)


def _guest():
    return support.make_employee(totp=False, kind="guest", state=UserState.ACTIVE)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def test_member_sends_message_and_history_shows_it():
    """FR-1193: участник пишет через `messenger.services.messages.send`, история видна."""
    owner, person = support.make_employee(), support.make_employee()
    collab = collabs.create(owner, title="Чат")
    _join(collab, person)
    sender = support.logged_in(person)
    done = sender.post(f"/collab/{collab.pk}/messages/", {"text": "Привет коллабе"})
    assert done.status_code == 302
    message = Message.objects.get(chat=collab.chat, author=person)
    page = sender.get(f"/collab/{collab.pk}/chat/").content.decode()
    assert "Привет коллабе" in page
    history = pages.chat_context(owner, collab)["messages"]
    assert [m.pk for m in history] == [message.pk]


def test_guest_message_is_signed_as_guest():
    """FR-1193, FR-1199: автор-гость подписан «Гость», без настоящего имени."""
    owner, guest = support.make_employee(), _guest()
    guest.full_name = "Настоящее Имя"
    guest.save(update_fields=["full_name"])
    collab = collabs.create(owner, title="Гость пишет")
    _join(collab, guest)
    Message.objects.create(chat=collab.chat, author=guest, text="От гостя", created_at=timezone.now())
    page = support.logged_in(owner).get(f"/collab/{collab.pk}/chat/").content.decode()
    assert "От гостя" in page and "Гость" in page
    assert "Настоящее Имя" not in page


def test_delete_own_message_and_refuse_other_message():
    """FR-1193: своё сообщение удаляется мягко, чужое — 403."""
    owner, person = support.make_employee(), support.make_employee()
    collab = collabs.create(owner, title="Удаление")
    _join(collab, person)
    own = Message.objects.create(chat=collab.chat, author=person, text="Моё", created_at=timezone.now())
    foreign = Message.objects.create(chat=collab.chat, author=owner, text="Чужое", created_at=timezone.now())
    client = support.logged_in(person)
    assert client.post(f"/collab/{collab.pk}/messages/{own.pk}/delete/").status_code == 302
    own.refresh_from_db()
    assert own.deleted_at is not None and own.text == ""
    assert client.post(f"/collab/{collab.pk}/messages/{foreign.pk}/delete/").status_code == 403


def test_unread_badge_in_collab_list():
    """FR-1193: непрочитанное видно в списке коллаб."""
    owner, person = support.make_employee(), support.make_employee()
    collab = collabs.create(owner, title="Счётчик")
    _join(collab, person)
    Message.objects.create(chat=collab.chat, author=person, text="Новое", created_at=timezone.now())
    page = support.logged_in(owner).get("/collab/").content.decode()
    assert "data-collab-unread" in page and ">1<" in page


def test_page_and_chat_query_budget(django_assert_max_num_queries):
    """NFR-860: страница коллабы и чат — не больше десяти запросов при многих участниках."""
    owner = support.make_employee()
    collab = collabs.create(owner, title="Бюджет")
    for _ in range(20):
        _join(collab, _employee())
    Message.objects.create(chat=collab.chat, author=owner, text="История", created_at=timezone.now())
    with django_assert_max_num_queries(10):
        data = pages.page_context(owner, collab)
        assert len(data["members"]) == 21
    with django_assert_max_num_queries(10):
        data = pages.chat_context(owner, collab)
        assert data["messages"]