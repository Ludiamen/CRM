"""Срез 028: реакции мессенджера (SPEC-028, FR-1107…FR-1109)."""
import pytest
from django.core.exceptions import PermissionDenied

from apps.messenger.services import messages as messages_service, reactions
from apps.messenger.services.errors import MessengerError
from tests import support, support_messenger as ms

pytestmark = pytest.mark.django_db


def _chat():
    first, second = ms.make_user(full_name="Первый Автор"), ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    return first, second, chat, ms.post(chat, first, "Привет")


def test_set_replace_and_remove_one_reaction():
    """FR-1107: одна реакция на пару, замена и снятие; чужая реакция не смешивается."""
    first, second, chat, message = _chat()
    assert reactions.set_reaction(message, second.user, "like") == "like"
    assert reactions.set_reaction(message, second.user, "laugh") == "laugh"
    assert reactions.counts_for([message], first.user)[message.pk]["laugh"]["count"] == 1
    assert reactions.counts_for([message], second.user)[message.pk]["laugh"]["mine"] is True
    assert reactions.set_reaction(message, second.user, "laugh") is None
    assert reactions.counts_for([message], first.user)[message.pk]["laugh"]["count"] == 0


def test_system_deleted_and_foreign_are_refused():
    """FR-1107, FR-1112: системное/удалённое не реагируется, посторонний — отказ."""
    first, second, chat, message = _chat()
    outsider = ms.make_user()
    with pytest.raises(PermissionDenied):
        reactions.set_reaction(message, outsider.user, "like")
    system = messages_service.send_system(chat, "Системная запись")
    with pytest.raises(MessengerError):
        reactions.set_reaction(system, second.user, "like")
    messages_service.delete(message, first.user)
    with pytest.raises(MessengerError):
        reactions.set_reaction(message, second.user, "like")
    with pytest.raises(MessengerError):
        reactions.set_reaction(message, second.user, "nope")


def test_counts_are_one_query_and_names_visible():
    """NFR-817: агрегаты одним запросом; FR-1108: имена поставивших."""
    first, second, chat, message = _chat()
    second_message = ms.post(chat, first, "Второе")
    reactions.set_reaction(message, second.user, "thanks")
    reactions.set_reaction(second_message, first.user, "like")
    from django.test.utils import CaptureQueriesContext
    from django.db import connection

    with CaptureQueriesContext(connection) as captured:
        counts = reactions.counts_for([message, second_message], first.user)
    assert len(captured) == 1
    assert counts[message.pk]["thanks"]["count"] == 1
    assert counts[second_message.pk]["like"]["mine"] is True
    assert reactions.people_for(message)["thanks"] == [second.user.full_name]

def test_reaction_view_htmx_fragment_and_permissions():
    """FR-1108/1109: HTMX-ответ с числом и своей реакцией; посторонний — 403, чужое — 404, кривой код — 400."""
    first, second, chat, message = _chat()
    response = second.client.post(f"/messenger/messages/{message.pk}/reaction/", {"kind": "like"},
                                  HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    html = response.content.decode()
    assert 'data-reaction-count="like">1<' in html and 'aria-pressed="true"' in html
    page = first.client.get(f"/messenger/chats/{chat.pk}/")
    assert page.status_code == 200 and "data-reactions" in page.content.decode()
    outsider = ms.make_user()
    assert outsider.client.post(f"/messenger/messages/{message.pk}/reaction/", {"kind": "like"}).status_code == 403
    assert second.client.post("/messenger/messages/999999/reaction/", {"kind": "like"}).status_code == 404
    assert second.client.post(f"/messenger/messages/{message.pk}/reaction/", {"kind": "nope"}).status_code == 400

