"""FR-912, FR-913, FR-915: контрактные тесты среза 016 (этап 3).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 3: реализация ещё не начата", strict=False)]


def test_unit_snapshot_excludes_invited():
    from apps.calendar.services import participants
    from tests import support

    assert hasattr(participants, "invite")
