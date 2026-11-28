"""Календари среза 016: ленивое заведение и аудитория (PLAN-016, T-16006)."""
from apps.calendar.models import Calendar
from apps.core.models import User


def for_user(user) -> Calendar:
    calendar, _ = Calendar.objects.get_or_create(kind=Calendar.Kind.USER, owner_user=user,
                                                 defaults={"title": ""})
    return calendar


def for_unit(unit) -> Calendar:
    calendar, _ = Calendar.objects.get_or_create(kind=Calendar.Kind.UNIT, owner_unit=unit,
                                                 defaults={"title": unit.name})
    return calendar


def for_company() -> Calendar:
    calendar, _ = Calendar.objects.get_or_create(kind=Calendar.Kind.COMPANY,
                                                 defaults={"title": "Календарь компании"})
    return calendar


def get_or_create(kind: str, *, user=None, unit=None) -> Calendar:
    if kind == Calendar.Kind.USER:
        return for_user(user)
    if kind == Calendar.Kind.UNIT:
        return for_unit(unit)
    return for_company()


def audience_ids(calendar: Calendar) -> frozenset[int]:
    """Номера сотрудников, которые видят события календаря без отдельного приглашения."""
    if calendar.kind == Calendar.Kind.COMPANY:
        return frozenset(User.objects.filter(state__in=("active", "blocked"))
                         .values_list("pk", flat=True))
    if calendar.kind == Calendar.Kind.UNIT and calendar.owner_unit_id:
        from apps.org.services import structure

        members = structure.subtree_member_ids([calendar.owner_unit_id])
        return frozenset(User.objects.filter(pk__in=members, state__in=("active", "blocked"))
                         .values_list("pk", flat=True))
    # Личный календарь не имеет «аудитории»: доступ даёт только участие в конкретном событии.
    return frozenset()
