"""FR-893: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = pytest.mark.django_db


def test_lazy_personal_calendar():
    from apps.calendar.services import calendars
    from tests import support

    user = support.make_employee()
    calendar = calendars.for_user(user)
    assert calendar.kind == "user" and calendar.owner_user_id == user.pk
    assert calendars.for_user(user).pk == calendar.pk


def test_company_and_unit_calendars_are_single():
    from apps.calendar.services import calendars
    from tests import support_org

    company = calendars.for_company()
    assert calendars.for_company().pk == company.pk
    unit = support_org.make_unit("Отдел календаря")
    first = calendars.for_unit(unit)
    assert calendars.for_unit(unit).pk == first.pk
    assert first.kind == "unit" and first.owner_unit_id == unit.pk
