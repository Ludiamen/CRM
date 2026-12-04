"""Допустимые согласующие отсутствия (SPEC-025, FR-1042).

Правило: исключения применяются на каждом уровне до проверки пустоты.
Прямые узлы сотрудника -> ближайший вышестоящий уровень по каждой ветке ->
держатели `org.manage`. Сотрудник и автор заявки не согласуют себя.
"""
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q

from apps.core.services import permissions
from apps.org.models import Membership, Unit, UnitRole


def _heads_query():
    return (Membership.objects.filter(mark__in=(Membership.Mark.HEAD, Membership.Mark.DEPUTY))
            .exclude(user__state="dismissed").select_related("user"))


def _admin_query(excluded):
    unit_admin = UnitRole.objects.filter(
        role__permissions__code="org.manage",
        unit__path__startswith=OuterRef("unit__path"),
    )
    members = Membership.objects.filter(Exists(unit_admin))
    return (get_user_model().objects.filter(
        Q(roles__permissions__code="org.manage") | Q(memberships__in=members),
        state__in=("active", "blocked")).exclude(pk__in=excluded).distinct())


def _index():
    units_by_user: dict[int, list[dict]] = {}
    for user_id, unit_id, path in Membership.objects.values_list("user_id", "unit_id", "unit__path"):
        units_by_user.setdefault(user_id, []).append({"pk": unit_id, "path": path})
    heads = list(_heads_query())
    by_unit: dict[int, list] = {}
    for row in heads:
        by_unit.setdefault(row.unit_id, []).append(row.user)
    admins = list(_admin_query(set()))
    return units_by_user, by_unit, admins


def _eligible(index, employee_id, author_id):
    units_by_user, by_unit, admins = index
    excluded = {employee_id}
    if author_id is not None:
        excluded.add(author_id)
    units = units_by_user.get(employee_id, [])

    def collect(unit_id):
        return [person for person in by_unit.get(unit_id, [])
                if person.pk not in excluded and person.state != "dismissed"]

    direct = []
    for unit in units:
        direct.extend(collect(unit["pk"]))
    if direct:
        return direct

    for distance in range(1, 100):
        level = []
        for unit in units:
            chain = [int(part) for part in unit["path"].split("/") if part]
            if distance < len(chain):
                level.extend(collect(chain[-1 - distance]))
        if level:
            return level

    return [person for person in admins if person.pk not in excluded]


def eligible_approvers(employee, *, author=None, on_date=None):
    """Список пользователей, которые вправе решить заявку; пустой список — решать некому."""
    people = _eligible(_index(), employee.pk, getattr(author, "pk", None))
    return sorted({person.pk: person for person in people}.values(),
                  key=lambda person: (person.full_name, person.pk))


def can_decide(actor, absence):
    """Входит ли `actor` в текущий допустимый набор заявки."""
    return any(person.pk == actor.pk for person in _eligible(_index(), absence.user_id, absence.author_id))


def is_manager_of(actor, employee):
    """Руководитель или заместитель **того же** узла, где состоит сотрудник (FR-1040)."""
    from apps.org.services import structure

    if getattr(actor, "state", None) == "dismissed":
        return False
    for unit in structure.units_of(employee):
        if any(person.pk == actor.pk for person in structure.unit_heads(unit.id)):
            return True
    return False


def can_create_for(actor, employee):
    """Сотрудник, руководитель/заместитель узла или администратор."""
    return (actor.pk == employee.pk or is_manager_of(actor, employee)
            or permissions.has_permission(actor, "org.manage"))


def resync_many(pending):
    """Пересчитать допустимых согласующих для набора `(pk, user_id, author_id)` одним индексом."""
    index = _index()
    for _pk, user_id, author_id in pending:
        _eligible(index, user_id, author_id)
    return len(pending)
