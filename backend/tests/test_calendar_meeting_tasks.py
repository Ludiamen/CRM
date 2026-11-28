"""FR-928, FR-932: контрактные тесты среза 016 (этап 5).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 5: реализация ещё не начата", strict=False)]


def test_task_from_agenda_is_idempotent():
    from apps.calendar.services import meeting_tasks

    assert hasattr(meeting_tasks, "create_from_item")
