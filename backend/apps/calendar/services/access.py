"""Права и видимость встреч (PLAN-016, T-16006; SPEC-016, FR-894, FR-895, FR-898, FR-923).

Правило одно: базовая аудитория — календарь события; к конкретному событию всегда имеют доступ
организатор, приглашённые и держатель права правки, но прочие события календаря им не раскрываются.
"""
from apps.calendar.models import Calendar, EventParticipant
from apps.calendar.services import calendars
from apps.core.services import permissions
from apps.org.services import structure

MANAGE = "meetings.manage"


def can_edit_calendar(actor, calendar: Calendar) -> bool:
    if not getattr(actor, "is_authenticated", False) or getattr(actor, "state", None) == "dismissed":
        return False
    if calendar.kind == Calendar.Kind.USER:
        return calendar.owner_user_id == actor.pk
    if calendar.kind == Calendar.Kind.COMPANY:
        return permissions.has_permission(actor, MANAGE)
    if calendar.kind == Calendar.Kind.UNIT and calendar.owner_unit_id:
        return calendar.owner_unit_id in structure.managed_units(actor)
    return False


def can_view_calendar(actor, calendar: Calendar) -> bool:
    if can_edit_calendar(actor, calendar):
        return True
    if not getattr(actor, "is_authenticated", False) or getattr(actor, "state", None) in ("dismissed", "invited"):
        return False
    return actor.pk in calendars.audience_ids(calendar)


def participant(actor, event):
    return EventParticipant.objects.filter(event=event, user=actor).first()


def can_view_event(actor, event) -> bool:
    if event.calendar.kind == Calendar.Kind.USER and event.calendar.owner_user_id == getattr(actor, "pk", None):
        return True
    if participant(actor, event) is not None:
        return True
    return can_view_calendar(actor, event.calendar)


def can_manage_event(actor, event) -> bool:
    """Право правки без учёта состояния события: организатор или держатель права календаря."""
    if getattr(actor, "state", None) == "dismissed":
        return False
    if event.calendar.kind == Calendar.Kind.USER:
        return event.organizer_id == actor.pk == event.calendar.owner_user_id
    return can_edit_calendar(actor, event.calendar)


def can_edit_event(actor, event) -> bool:
    if event.state != "active" or getattr(actor, "state", None) == "dismissed":
        return False
    if event.calendar.kind == Calendar.Kind.USER:
        return event.organizer_id == actor.pk == event.calendar.owner_user_id
    return can_edit_calendar(actor, event.calendar)


def can_answer(actor, event) -> bool:
    row = participant(actor, event)
    return (event.state == "active" and row is not None and row.status != EventParticipant.Status.ORGANIZER
            and getattr(actor, "state", None) != "dismissed")
