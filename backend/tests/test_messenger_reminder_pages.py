"""T-30010…T-30015: страницы и действия напоминания о сообщении (SPEC-030).

Проверяются меню действий, пресеты и своё время, ошибки у поля, замена,
отмена, 404 не-участника, удалённое и системное сообщение, отображение
ожидающего напоминания и один запрос выборки на список сообщений.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db


def _url(message, action=""):
    base = f"/messenger/messages/{message.pk}/remind/"
    return base + action


def _chat_url(chat):
    return f"/messenger/chats/{chat.pk}/"


def _custom(days=1):
    return (timezone.now() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def test_page_shows_remind_action_for_participant():
    """FR-1138, FR-1147: в меню живого сообщения есть «Напомнить», форма доступна с клавиатуры."""
    author, reader = messenger.make_user(), messenger.make_user()
    message = messenger.post(messenger.personal(author, reader), author, text="Напомните мне")
    response = reader.client.get(_chat_url(message.chat))
    assert response.status_code == 200
    html = response.content.decode()
    assert "Напомнить" in html and "data-message-reminder" in html
    assert "datetime-local" in html and "20 минут" in html


def test_set_preset_and_page_shows_pending_time():
    """FR-1138, FR-1139, FR-1140: пресет создаёт ожидающее напоминание, время видно у сообщения."""
    author, reader = messenger.make_user(), messenger.make_user()
    message = messenger.post(messenger.personal(author, reader), author, text="Пресет")
    response = reader.client.post(_url(message), {"preset": "20m"}, HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    html = response.content.decode()
    assert "data-reminder-pending" in html and "Отменить напоминание" in html
    row = support.model("messenger.MessageReminder").objects.get(message=message, user=reader.user)
    assert row.state == "pending"
    assert row.remind_at > timezone.now() + timedelta(minutes=15)

    page = reader.client.get(_chat_url(message.chat)).content.decode()
    assert "data-reminder-pending" in page


def test_custom_time_and_errors_keep_value():
    """FR-1139: своё время сохраняется; прошлое и неверный формат дают ошибку у поля без потери ввода."""
    author, reader = messenger.make_user(), messenger.make_user()
    message = messenger.post(messenger.personal(author, reader), author)
    Reminder = support.model("messenger.MessageReminder")

    response = reader.client.post(_url(message), {"preset": "custom", "remind_custom": _custom()},
                                  HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    row = Reminder.objects.get(message=message, user=reader.user)
    assert row.state == "pending"

    past = (timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    response = reader.client.post(_url(message), {"preset": "custom", "remind_custom": past},
                                  HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    html = response.content.decode()
    assert "должно быть в будущем" in html
    assert f'value="{past}"' in html
    assert Reminder.objects.get(message=message, user=reader.user).remind_at == row.remind_at

    response = reader.client.post(_url(message), {"preset": "custom", "remind_custom": "не дата"},
                                  HTTP_HX_REQUEST="true")
    assert "Выберите время напоминания" in response.content.decode()


def test_replace_and_cancel_from_actions():
    """FR-1140: замена обновляет ту же строку, отмена переводит в `cancelled`."""
    author, reader = messenger.make_user(), messenger.make_user()
    message = messenger.post(messenger.personal(author, reader), author)
    Reminder = support.model("messenger.MessageReminder")
    first = _custom(days=1)
    second = _custom(days=2)

    assert reader.client.post(_url(message), {"preset": "custom", "remind_custom": first},
                              HTTP_HX_REQUEST="true").status_code == 200
    assert reader.client.post(_url(message), {"preset": "custom", "remind_custom": second},
                              HTTP_HX_REQUEST="true").status_code == 200
    assert Reminder.objects.filter(message=message, user=reader.user).count() == 1

    response = reader.client.post(_url(message, "cancel/"), HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    assert "data-reminder-pending" not in response.content.decode()
    assert Reminder.objects.get(message=message, user=reader.user).state == "cancelled"


def test_non_member_gets_404_and_system_or_deleted_message_is_rejected():
    """FR-1138, FR-1143: чужой — 404; системное и удалённое сообщение не напоминаются."""
    author, reader, outsider = messenger.make_user(), messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author, text="Живое")
    assert outsider.client.post(_url(message), {"preset": "20m"}).status_code == 404

    system = support.model("messenger.Message").objects.create(
        chat=chat, author=None, is_system=True, text="Системная", created_at=timezone.now())
    response = reader.client.post(_url(system), {"preset": "20m"}, HTTP_HX_REQUEST="true")
    assert response.status_code == 400 and "Сообщение не найдено" in response.content.decode()
    assert not support.model("messenger.MessageReminder").objects.filter(message=system).exists()

    deleted = messenger.post(chat, author, text="", deleted_at=timezone.now())
    response = reader.client.post(_url(deleted), {"preset": "20m"}, HTTP_HX_REQUEST="true")
    assert response.status_code == 400 and "Сообщение не найдено" in response.content.decode()
    assert not support.model("messenger.MessageReminder").objects.filter(message=deleted).exists()


def test_message_items_reads_pending_once(monkeypatch):
    """NFR-831: выборка ожидающих напоминаний — один вызов на список сообщений."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    messages = [messenger.post(chat, author, text=f"Сообщение {number}") for number in range(5)]
    from apps.messenger.views import pages

    calls = []
    original = pages.reminder_service.pending_for

    def spy(user, message_ids):
        calls.append(list(message_ids))
        return original(user, message_ids)

    monkeypatch.setattr(pages.reminder_service, "pending_for", spy)
    pages.message_items(messages, reader.user, chat)
    assert len(calls) == 1
    assert sorted(calls[0]) == sorted(message.pk for message in messages)


def test_reminder_actions_are_post_only():
    """FR-1138: действие напоминания принимает только POST."""
    author, reader = messenger.make_user(), messenger.make_user()
    message = messenger.post(messenger.personal(author, reader), author)
    assert reader.client.get(_url(message)).status_code == 405
    assert reader.client.get(_url(message, "cancel/")).status_code == 405