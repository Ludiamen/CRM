"""FR-906: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_conflict_is_warning_not_error():
    from apps.calendar.services import availability
    from tests import support

    actor = support.make_employee()
    assert availability.conflicts(actor, [], None, None) == []
