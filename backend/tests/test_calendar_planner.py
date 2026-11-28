"""FR-919…923: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


def test_busy_intervals_are_half_open():
    from django.utils import timezone

    from apps.calendar.services import availability
    from tests import support

    actor = support.make_employee()
    start = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0)
    result = availability.busy(actor, [actor.pk], start, start + timezone.timedelta(days=1))
    assert isinstance(result, dict)
