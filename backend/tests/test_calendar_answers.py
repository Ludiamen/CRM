"""FR-914…918: контрактные тесты среза 016 (этап 3).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 3: реализация ещё не начата", strict=False)]


def test_answer_maybe_with_comment():
    from apps.calendar.services import participants

    assert hasattr(participants, "answer")
