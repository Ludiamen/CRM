"""FR-907…909: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=False)]


def test_monthly_skips_missing_day():
    from apps.calendar.services import recurrence

    assert hasattr(recurrence, "occurrences")
