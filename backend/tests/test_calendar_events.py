"""FR-901…904, FR-941: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_event_rejects_cross_midnight():
    from apps.calendar.services import events
    from tests import support

    actor = support.make_employee()
    result = events.create_event(actor, kind="user", title="Вечер", date="2026-12-01",
                                 start="23:30", end="00:30", participants=())
    assert not result.ok and result.errors
