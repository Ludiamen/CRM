"""Срез 028: закрепления мессенджера (SPEC-028, FR-1110…FR-1112, NFR-818)."""
import pytest
from django.core.exceptions import PermissionDenied

from apps.messenger.services import chats, messages as messages_service, pins
from apps.messenger.services.errors import MessengerError
from tests import support, support_messenger as ms

pytestmark = pytest.mark.django_db


def test_personal_pin_is_personal_and_orders_list():
    """FR-1110, NFR-818: пин поднимает чат только у владельца и идёт по времени закрепления."""
    first, second, third = ms.make_user(full_name="Первый"), ms.make_user(full_name="Второй"), ms.make_user(full_name="Третий")
    older = ms.personal(first, second)
    newer = ms.personal(third, first)
    ms.post(older, second, "старое")
    ms.post(newer, third, "новое")
    assert [row.id for row in chats.rows(first.user) if row.kind == "personal"] == [newer.pk, older.pk]
    assert pins.toggle_chat(older, first.user) is True
    assert pins.toggle_chat(newer, first.user) is True
    assert [row.id for row in chats.rows(first.user) if row.kind == "personal"][:2] == [newer.pk, older.pk]
    assert pins.pinned_chat_ids(first.user) == {older.pk, newer.pk}
    # у собеседника порядок прежний, пин не виден
    assert pins.pinned_chat_ids(second.user) == set()
    assert [row.id for row in chats.rows(second.user) if row.kind == "personal"] == [older.pk]
    assert pins.toggle_chat(older, first.user) is False
    assert pins.pinned_chat_ids(first.user) == {newer.pk}


def test_message_pin_one_per_chat_audit_and_unpin():
    """FR-1111, NFR-821: один пин на чат, замена, журнал без текста, снятие."""
    first, second, chat = ms.make_user(full_name="Первый"), ms.make_user(full_name="Второй"), None
    chat = ms.personal(first, second)
    one = ms.post(chat, first, "Первый текст")
    two = ms.post(chat, second, "Второй текст")
    pins.pin_message(chat, one, second.user)
    assert pins.pinned_for(chat, first.user).message_id == one.pk
    pins.pin_message(chat, two, first.user)
    assert pins.pinned_for(chat, second.user).message_id == two.pk
    events = list(support.model("core.AuditEvent").objects.filter(action="messenger.pinned").order_by("pk"))
    assert len(events) == 2 and "Второй текст" not in str(events[-1].after)
    assert pins.unpin_message(chat, first.user) is True
    assert pins.pinned_for(chat, first.user) is None
    assert pins.unpin_message(chat, first.user) is False


def test_deleted_message_removes_pin_and_outsider_refused():
    """FR-1111/1112: удаление снимает пин; посторонний не закрепляет."""
    first, second, chat = ms.make_user(), ms.make_user(), None
    chat = ms.personal(first, second)
    message = ms.post(chat, first, "Удаляемое")
    outsider = ms.make_user()
    with pytest.raises(PermissionDenied):
        pins.pin_message(chat, message, outsider.user)
    pins.pin_message(chat, message, second.user)
    messages_service.delete(message, first.user)
    assert pins.pinned_for(chat, second.user) is None
    assert not support.model("messenger.ChatPinnedMessage").objects.filter(chat=chat).exists()


def test_system_message_cannot_be_pinned():
    first, second = ms.make_user(), ms.make_user()
    chat = ms.personal(first, second)
    system = messages_service.send_system(chat, "Системная")
    with pytest.raises(MessengerError):
        pins.pin_message(chat, system, first.user)

def test_pinned_by_cascades_on_user_delete():
    """NFR-822: удаление сотрудника не блокируется пином и убирает его (CASCADE)."""
    from django.db import models

    from apps.messenger.models import ChatPinnedMessage

    assert ChatPinnedMessage._meta.get_field("pinned_by").remote_field.on_delete is models.CASCADE



def test_pin_views_list_and_chat_banner():
    """FR-1110/1111: кнопка в списке, порядок, полоса в чате и снятие."""
    first, second = ms.make_user(full_name="Первый Вид"), ms.make_user(full_name="Второй Вид")
    chat = ms.personal(first, second)
    message = ms.post(chat, second, "Важное сообщение для пина")
    listing = first.client.get("/messenger/")
    assert listing.status_code == 200 and "data-pin-chat" in listing.content.decode()
    response = first.client.post(f"/messenger/chats/{chat.pk}/pin/")
    assert response.status_code == 302
    html = first.client.get("/messenger/").content.decode()
    assert 'data-pinned="1"' in html
    assert first.client.post(f"/messenger/chats/{chat.pk}/pin-message/", {"message_id": message.pk}).status_code == 302
    page = first.client.get(f"/messenger/chats/{chat.pk}/")
    body = page.content.decode()
    assert "data-pinned-message" in body and "Важное сообщение для пина" in body
    assert 'data-action="pin"' in body
    assert first.client.post(f"/messenger/chats/{chat.pk}/unpin-message/").status_code == 302
    assert "data-pinned-message" not in first.client.get(f"/messenger/chats/{chat.pk}/").content.decode()

