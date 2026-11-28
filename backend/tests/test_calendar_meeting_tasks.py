"""FR-928, FR-932: контрактные тесты среза 016 (этап 5).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 5: реализация ещё не начата", strict=True)]


def test_task_from_agenda_is_idempotent():
    from django.utils import timezone

    from apps.calendar.services import meeting_tasks
    from tests import support

    actor = support.make_employee()
    now = timezone.now()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Планёрка", start_at=now, end_at=now + timezone.timedelta(hours=1), organizer=actor)
    meeting = support.model("calendar.Meeting").objects.create(event=event)
    item = support.model("calendar.AgendaItem").objects.create(meeting=meeting, position=1, title="Вопрос")
    first = meeting_tasks.create_from_item(actor, item)
    second = meeting_tasks.create_from_item(actor, item)
    assert first == second
