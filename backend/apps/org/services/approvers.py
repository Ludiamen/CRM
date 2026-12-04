"""Допустимые согласующие отсутствия (SPEC-025, FR-1042).

Правило: исключения применяются на каждом уровне до проверки пустоты.
Прямые узлы сотрудника -> ближайший вышестоящий уровень по каждой ветке ->
держатели `org.manage` (личные роли и роли узлов-предков).
"""
from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.core.services import permissions
from apps.org.models import Membership, UnitRole


def _admin_users():
    role_paths = list(UnitRole.objects.filter(role__permissions__code="org.manage")
                      .values_list("unit__path", flat=True))
    unit_condition = Q()
    for path in role_paths:
        unit_condition |= Q(memberships__unit__path__startswith=path)
    return get_user_model().objects.filter(
        Q(roles__permissions__code="org.manage") | unit_condition,
        state__in=("active", "blocked")).distinct()


def _index():
    """Членства и держатели org.manage двумя запросами; дальше всё в памяти."""
    memberships = list(Membership.objects.select_related("user", "unit"))
    admin_users = list(_admin_users())
    units_by_user: dict[int, list[dict]] = {}
    heads_by_unit: dict[int, list] = {}
    admins = {person.pk for person in admin_users}
    users_by_id = {row.user_id: row.user for row in memberships}
    for person in admin_users:
        users_by_id[person.pk] = person
    for row in memberships:
        units_by_user.setdefault(row.user_id, []).append(
            {"pk": row.unit_id, "path": row.unit.path, "mark": row.mark})
        if row.mark in ("head", "deputy") and row.user.state != "dismissed":
            heads_by_unit.setdefault(row.unit_id, []).append(row.user_id)
    return units_by_user, heads_by_unit, admins, users_by_id


def _eligible(index, employee_id, author_id):
    units_by_user, heads_by_unit, admins, _users = index
    excluded = {employee_id}
    if author_id is not None:
        excluded.add(author_id)
    units = units_by_user.get(employee_id, [])

    def people(ids):
        return [person_id for person_id in ids if person_id not in excluded]

    direct = []
    for unit in units:
        direct.extend(people(heads_by_unit.get(unit["pk"], [])))
    if direct:
        return [{"pk": pk} for pk in direct]

    for distance in range(1, 100):
        level = []
        for unit in units:
            chain = [int(part) for part in unit["path"].split("/") if part]
            if distance < len(chain):
                level.extend(people(heads_by_unit.get(chain[-1 - distance], [])))
        if level:
            return [{"pk": pk} for pk in level]

    return [{"pk": pk} for pk in admins if pk not in excluded]


def eligible_approvers(employee, *, author=None, on_date=None):
    """Список допустимых согласующих (упрощённые объекты с `pk`); пустой — решать некому."""
    index = _index()
    ids = _eligible(index, employee.pk, getattr(author, "pk", None))
    users_by_id = index[3]
    return sorted([users_by_id[row["pk"]] for row in ids if row["pk"] in users_by_id],
                  key=lambda person: (person.full_name, person.pk))


def can_decide(actor, absence):
    """Входит ли `actor` в текущий допустимый набор заявки."""
    return any(row["pk"] == actor.pk for row in _eligible(_index(), absence.user_id, absence.author_id))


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
