"""FR-924…927, FR-929…931: контрактные тесты среза 016 (этап 5).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 5: реализация ещё не начата", strict=False)]


def test_meeting_states():
    from apps.calendar.services import meetings

    assert hasattr(meetings, "set_state")
