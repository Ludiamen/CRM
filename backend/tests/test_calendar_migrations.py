"""T-16005, этап 1: схема и права среза 016 (FR-896, FR-944)."""
import pytest
from django.db import IntegrityError, transaction

from tests import factories

pytestmark = pytest.mark.django_db


def _calendar(kind, **extra):
    from apps.calendar.models import Calendar

    return Calendar.objects.create(kind=kind, **extra)


def test_calendar_migration_follows_permission():
    from django.db import connections
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    dependencies = loader.disk_migrations[("calendar", "0001_initial")].dependencies
    assert ("core", "0019_meetings_permission") in dependencies


def test_permission_created_and_granted():
    from apps.core.models import Permission, Role

    permission = Permission.objects.get(code="meetings.manage")
    assert permission.title == "Управление встречами и календарём компании"
    admin = Role.objects.get(name="Администратор портала", is_builtin=True)
    assert admin.permissions.filter(code="meetings.manage").exists()


def test_existing_working_calendar_permission_untouched():
    from apps.core.models import Permission

    permission = Permission.objects.get(code="calendar.manage")
    assert permission.title == "Рабочий календарь"


def test_calendar_owner_matches_kind():
    user = factories.make_user()
    _calendar("user", owner_user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        _calendar("user")
    _calendar("company")
    with pytest.raises(IntegrityError), transaction.atomic():
        _calendar("company", owner_user=user)


def test_company_calendar_is_single():
    _calendar("company")
    with pytest.raises(IntegrityError), transaction.atomic():
        _calendar("company")


def test_event_time_and_recurrence_constraints():
    from apps.calendar.models import Calendar, Event
    from django.utils import timezone

    user = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(calendar=calendar, title="Встреча", start_at=now, end_at=now, organizer=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(calendar=calendar, title="Серия", start_at=now, end_at=now + timezone.timedelta(hours=1),
                             organizer=user, recurrence="daily")


def test_one_organizer_per_event():
    from apps.calendar.models import Calendar, Event, EventParticipant
    from django.utils import timezone

    user = factories.make_user()
    other = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    event = Event.objects.create(calendar=calendar, title="Встреча", start_at=now,
                                 end_at=now + timezone.timedelta(hours=1), organizer=user)
    EventParticipant.objects.create(event=event, user=user, status="organizer")
    with pytest.raises(IntegrityError), transaction.atomic():
        EventParticipant.objects.create(event=event, user=other, status="organizer")


def test_agenda_and_protocol_positions_are_unique():
    from django.utils import timezone

    from apps.calendar.models import AgendaItem, Calendar, Event, Meeting, ProtocolItem

    user = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    event = Event.objects.create(calendar=calendar, title="Планёрка", start_at=now,
                                 end_at=now + timezone.timedelta(hours=1), organizer=user)
    meeting = Meeting.objects.create(event=event)
    AgendaItem.objects.create(meeting=meeting, position=1, title="Вопрос")
    ProtocolItem.objects.create(meeting=meeting, position=1, text="Решение")
    with pytest.raises(IntegrityError), transaction.atomic():
        AgendaItem.objects.create(meeting=meeting, position=1, title="Дубль")
    with pytest.raises(IntegrityError), transaction.atomic():
        ProtocolItem.objects.create(meeting=meeting, position=1, text="Дубль")


def test_agenda_task_number_is_positive():
    from django.utils import timezone

    from apps.calendar.models import AgendaItem, Calendar, Event, Meeting

    user = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    event = Event.objects.create(calendar=calendar, title="Планёрка", start_at=now,
                                 end_at=now + timezone.timedelta(hours=1), organizer=user)
    meeting = Meeting.objects.create(event=event)
    with pytest.raises(IntegrityError), transaction.atomic():
        AgendaItem.objects.create(meeting=meeting, position=1, title="Вопрос", task_number=0)


def test_meetings_permission_migration_is_reversible():
    import importlib

    from django.db import migrations as migration_ops

    module = importlib.import_module("apps.core.migrations.0019_meetings_permission")
    runtime = [op for op in module.Migration.operations if isinstance(op, migration_ops.RunPython)]
    assert runtime and runtime[0].reverse_code is not None


def test_calendar_migration_has_no_irreversible_operations():
    import importlib

    from django.db import migrations as migration_ops

    module = importlib.import_module("apps.calendar.migrations.0001_initial")
    assert not [op for op in module.Migration.operations
                if isinstance(op, (migration_ops.RunPython, migration_ops.RunSQL))]


def test_meeting_finished_at_consistency():
    from apps.calendar.models import Calendar, Event, Meeting
    from django.utils import timezone

    user = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    event = Event.objects.create(calendar=calendar, title="Планёрка", start_at=now,
                                 end_at=now + timezone.timedelta(hours=1), organizer=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        Meeting.objects.create(event=event, state="finished")
