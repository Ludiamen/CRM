"""T-30001…T-30009: модель, службы и обход напоминаний о сообщении (SPEC-030).

Проверяются постановка и замена, границы времени, доступ участника, отмена,
мягкое удаление, минутный обход, повторный запуск, потеря доступа, журнал без
текста и правило актуальности. Тесты идут через службы среза, как требует
CONTRACT-008: код на уровне модуля не импортируется, модели — через
`support.model`.
"""
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db


def _model(name):
    return support.model(f"messenger.{name}")


def _reminders():
    from apps.messenger.services import reminders

    return reminders


def _delete(message, author):
    from apps.messenger.services import messages

    return messages.delete(message, author)


def _audit(action):
    return support.model("core.AuditEvent").objects.filter(action=action).order_by("id")


def _notifications():
    return support.model("notify.Notification").objects.filter(kind="messenger.reminder")


def test_set_creates_pending_and_replaces_same_row():
    """FR-1137, FR-1140: одно ожидающее на пару; замена обновляет время, не создавая вторую строку."""
    author, reader = messenger.make_user(full_name="Автор Напоминания"), messenger.make_user(full_name="Читатель")
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author, text="Текст для напоминания")
    now = timezone.now()

    row = _reminders().set_reminder(message, reader.user, now + timedelta(hours=1))
    assert row.state == "pending"
    assert _model("MessageReminder").objects.filter(message=message, user=reader.user).count() == 1

    later = now + timedelta(hours=2)
    again = _reminders().set_reminder(message, reader.user, later)
    assert again.pk == row.pk
    assert again.remind_at == later
    assert _model("MessageReminder").objects.filter(message=message, user=reader.user).count() == 1


def test_pending_unique_constraint_holds_one_row():
    """FR-1137, NFR-832: частичный уникальный индекс не даёт двум ожидающим строкам одной пары."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author)
    now = timezone.now()
    Reminder = _model("MessageReminder")
    Reminder.objects.create(message=message, user=reader.user, remind_at=now + timedelta(hours=1),
                            created_at=now)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Reminder.objects.create(message=message, user=reader.user, remind_at=now + timedelta(hours=2),
                                    created_at=now)


def test_validate_moment_bounds_and_naive_time():
    """FR-1139: прошлое и дальше года отклоняются, наивное время трактуется по Москве."""
    from apps.messenger.services.errors import MessengerError

    reminders = _reminders()
    now = timezone.now()
    with pytest.raises(MessengerError) as past:
        reminders.validate_moment(now - timedelta(seconds=1), now)
    assert past.value.code == "reminder_past"
    with pytest.raises(MessengerError) as far:
        reminders.validate_moment(now + timedelta(days=366), now)
    assert far.value.code == "reminder_far"
    naive = (now + timedelta(days=1)).replace(tzinfo=None)
    checked = reminders.validate_moment(naive, now)
    assert timezone.is_aware(checked) and checked.utcoffset() == timedelta(hours=3)
    assert reminders.preset_moment("20m", now) == now + timedelta(minutes=20)


def test_set_rejects_non_member_system_and_deleted_message():
    """FR-1138, FR-1143: чужой получает отказ доступа, система и удалённое сообщение не напоминаются."""
    from django.core.exceptions import PermissionDenied
    from apps.messenger.services.errors import MessengerError

    author, reader, outsider = messenger.make_user(), messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author)
    now = timezone.now()
    with pytest.raises(PermissionDenied):
        _reminders().set_reminder(message, outsider.user, now + timedelta(hours=1))

    system = _model("Message").objects.create(chat=chat, author=None, is_system=True, text="Системная",
                                              created_at=now)
    with pytest.raises(MessengerError) as system_error:
        _reminders().set_reminder(system, reader.user, now + timedelta(hours=1))
    assert system_error.value.code == "message_missing"

    deleted = messenger.post(chat, author, text="", deleted_at=now)
    with pytest.raises(MessengerError) as deleted_error:
        _reminders().set_reminder(deleted, reader.user, now + timedelta(hours=1))
    assert deleted_error.value.code == "message_missing"


def test_cancel_and_delete_cancel_pending():
    """FR-1140, FR-1143: отмена и мягкое удаление переводят ожидающее в `cancelled`."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author)
    now = timezone.now()
    reminders = _reminders()

    reminders.set_reminder(message, reader.user, now + timedelta(hours=1))
    assert reminders.cancel_reminder(message, reader.user) is True
    assert _model("MessageReminder").objects.get(message=message, user=reader.user).state == "cancelled"
    assert reminders.cancel_reminder(message, reader.user) is False

    reminders.set_reminder(message, reader.user, now + timedelta(hours=1))
    _delete(message, author.user)
    assert (_model("MessageReminder").objects.filter(message=message, user=reader.user)
            .order_by("-pk").first().state) == "cancelled"


def test_pending_for_returns_own_pending_only():
    """FR-1140, NFR-831: выборка ожидающих — одним запросом и только текущего сотрудника."""
    author, reader, other = messenger.make_user(), messenger.make_user(), messenger.make_user()
    chat = messenger.group(author, [reader, other])
    first = messenger.post(chat, author, text="Первый")
    second = messenger.post(chat, author, text="Второй")
    now = timezone.now()
    reminders = _reminders()
    reminders.set_reminder(first, reader.user, now + timedelta(hours=1))
    reminders.set_reminder(second, other.user, now + timedelta(hours=1))

    rows = reminders.pending_for(reader.user, [first.pk, second.pk])
    assert list(rows) == [first.pk]
    assert rows[first.pk].user_id == reader.user.pk


def test_run_sends_notification_and_marks_sent():
    """FR-1141, FR-1142, FR-1144: обход создаёт уведомление, текст с отрывком, ссылка на сообщение."""
    author, reader = messenger.make_user(full_name="Автор Сообщения"), messenger.make_user(full_name="Получатель")
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author, text="Проверка напоминания")
    now = timezone.now()
    _reminders().set_reminder(message, reader.user, now + timedelta(hours=1))

    result = _reminders().run(now + timedelta(hours=2))
    assert result.reminded == 1 and result.failed == []
    row = _model("MessageReminder").objects.get(message=message, user=reader.user)
    assert row.state == "sent" and row.sent_at is not None
    note = _notifications().get(user=reader.user)
    assert "Проверка напоминания" in note.text
    assert "Автор Сообщения" in note.text and "«" in note.text
    assert note.url == f"/messenger/chats/{chat.pk}/#m{message.pk}"
    assert note.object_ref == f"messenger.reminder:{row.pk}"
    assert _reminders().still_relevant(reader.user.pk, note.object_ref) is True


def test_run_twice_does_not_duplicate():
    """FR-1142, NFR-832: повторный запуск и второй процесс не отправляют уже отправленное."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author)
    now = timezone.now()
    _reminders().set_reminder(message, reader.user, now + timedelta(hours=1))
    assert _reminders().run(now + timedelta(hours=2)).reminded == 1
    assert _reminders().run(now + timedelta(hours=3)).reminded == 0
    assert _notifications().count() == 1


def test_run_cancels_deleted_message_and_lost_member():
    """FR-1143: удалённое сообщение и выход из чата отменяют напоминание без уведомления."""
    author, reader, other = messenger.make_user(), messenger.make_user(), messenger.make_user()
    chat = messenger.group(author, [reader, other])
    message = messenger.post(chat, author, text="Скоро удалю")
    now = timezone.now()
    reminders = _reminders()
    reminders.set_reminder(message, reader.user, now + timedelta(hours=1))
    _delete(message, author.user)
    result = reminders.run(now + timedelta(hours=2))
    assert result.reminded == 0
    assert _model("MessageReminder").objects.get(message=message, user=reader.user).state == "cancelled"
    assert _notifications().count() == 0

    second = messenger.post(chat, author, text="Останусь")
    reminders.set_reminder(second, other.user, now + timedelta(hours=1))
    _model("ChatMember").objects.filter(chat=chat, user=other.user).delete()
    result = reminders.run(now + timedelta(hours=2))
    assert result.reminded == 0
    assert _model("MessageReminder").objects.get(message=second, user=other.user).state == "cancelled"
    assert _notifications().count() == 0


def test_audit_has_no_message_text():
    """FR-1144: журнал хранит чат и время, но не текст сообщения."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author, text="Секретный текст сообщения")
    _reminders().set_reminder(message, reader.user, timezone.now() + timedelta(hours=1))
    row = _audit("messenger.reminder_created").get()
    assert row.object_type == "messenger.message" and row.object_id == str(message.pk)
    assert row.after["chat_id"] == chat.pk and "remind_at" in row.after
    assert "Секретный текст" not in str(row.after)


def test_reminder_text_without_text_and_still_relevant_after_delete():
    """FR-1141, FR-1144: сообщение без текста даёт текст без отрывка; удаление снимает актуальность."""
    author, reader = messenger.make_user(), messenger.make_user()
    chat = messenger.personal(author, reader)
    message = messenger.post(chat, author, text="")
    now = timezone.now()
    reminder = _reminders().set_reminder(message, reader.user, now + timedelta(hours=1))
    assert ":" not in _reminders().text_for(reminder)
    assert _reminders().still_relevant(reader.user.pk, f"messenger.reminder:{reminder.pk}") is False

    reminder.state = "sent"
    reminder.save(update_fields=["state"])
    assert _reminders().still_relevant(reader.user.pk, f"messenger.reminder:{reminder.pk}") is True
    _delete(message, author.user)
    assert _reminders().still_relevant(reader.user.pk, f"messenger.reminder:{reminder.pk}") is False