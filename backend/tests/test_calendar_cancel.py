"""FR-905, FR-933: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_cancel_keeps_event_for_organizer():
    from apps.calendar.services import events
    from tests import support

    actor = support.make_employee()
    event = events.create_event(actor, kind="user", title="Встреча", date="2026-12-01",
                                start="10:00", end="11:00", participants=())
    events.cancel_event(actor, event, reason="Не нужно")
    assert event.state == "cancelled"
