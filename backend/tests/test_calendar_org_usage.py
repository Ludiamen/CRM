"""T-16004/T-16005: удаление узла с событиями встреч (FR-899)."""
import pytest
from django.utils import timezone

from tests import factories, support_org

pytestmark = pytest.mark.django_db


def _unit_with_event(with_event=True):
    from apps.calendar.models import Calendar, Event
    from apps.calendar import units

    unit = support_org.make_unit("Отдел встреч")
    if with_event:
        user = factories.make_user()
        calendar = Calendar.objects.create(kind="unit", owner_unit=unit)
        Event.objects.create(calendar=calendar, title="Событие", start_at=timezone.now(),
                             end_at=timezone.now() + timezone.timedelta(hours=1), organizer=user)
    return unit, units


def test_unit_with_event_is_in_use():
    unit, units = _unit_with_event()
    assert units.unit_usage(unit.pk)


def test_empty_unit_is_free():
    unit, units = _unit_with_event(with_event=False)
    assert units.unit_usage(unit.pk) == ""
