"""FR-902: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_moscow_time_is_stored_in_utc():
    from apps.calendar.services import events
    from tests import support

    actor = support.make_employee()
    event = events.create_event(actor, kind="user", title="Встреча", date="2026-12-01",
                                start="10:00", end="11:00", participants=())
    assert event.start_at.utcoffset().total_seconds() == 0
