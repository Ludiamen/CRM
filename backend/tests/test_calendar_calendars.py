"""FR-893: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_lazy_personal_calendar():
    from apps.calendar.services import calendars
    from tests import support

    user = support.make_employee()
    calendar = calendars.for_user(user)
    assert calendar.kind == "user" and calendar.owner_user_id == user.pk
    assert calendars.for_user(user).pk == calendar.pk
