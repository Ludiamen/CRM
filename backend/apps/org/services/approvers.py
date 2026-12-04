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
    """Список допустимых согласующих (упрощённые объекты с `pk`); пустой — решать некому.

    Идёт через общий обход получателей в режиме совместимости 025
    (`allowed_states=None`: приглашённые и заблокированные допустимы, уволенные нет).
    """
    rows = eligible_with_basis(employee, author=author, allowed_states=None)
    return [row["user"] for row in rows]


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


# --- получатели рабочего отчёта (SPEC-026, FR-1061) -------------------------------------------
#
# Отдельный индекс и обход, чтобы не менять наблюдаемое поведение `eligible_approvers` 025:
# политика `allowed_states` применяется внутри каждого уровня до проверки пустоты.

_BASIS_RANK = {"head": 0, "deputy": 1, "manage": 2}


def _recipient_index(allowed_states):
    if allowed_states is None:
        allowed_states = ("active", "blocked", "invited")
    memberships = list(Membership.objects.select_related("user", "unit"))
    admin_users = [person for person in _admin_users() if person.state in allowed_states]
    users_by_id = {row.user_id: row.user for row in memberships}
    units_by_user: dict[int, list[dict]] = {}
    heads_by_unit: dict[int, list[tuple[int, str, int]]] = {}
    paths: dict[int, str] = {}
    for row in memberships:
        users_by_id[row.user_id] = row.user
        paths[row.unit_id] = row.unit.path
        units_by_user.setdefault(row.user_id, []).append(
            {"pk": row.unit_id, "path": row.unit.path, "mark": row.mark})
        if row.mark in ("head", "deputy") and row.user.state in allowed_states:
            basis = "head" if row.mark == "head" else "deputy"
            heads_by_unit.setdefault(row.unit_id, []).append((row.user_id, basis, row.unit_id))
    for person in admin_users:
        users_by_id[person.pk] = person
    return units_by_user, heads_by_unit, paths, admin_users, users_by_id


def _pick_basis(rows, paths, excluded):
    best: dict[int, tuple] = {}
    for user_id, basis, unit_id in rows:
        if user_id in excluded:
            continue
        key = (_BASIS_RANK[basis], paths.get(unit_id, ""))
        if user_id not in best or key < best[user_id][0]:
            best[user_id] = (key, basis, unit_id)
    return best


def _eligible_with_basis(index, employee_id, author_id):
    units_by_user, heads_by_unit, paths, admin_users, _users = index
    excluded = {employee_id}
    if author_id is not None:
        excluded.add(author_id)
    units = units_by_user.get(employee_id, [])

    def direct():
        rows = []
        for unit in units:
            rows.extend(heads_by_unit.get(unit["pk"], []))
        return _pick_basis(rows, paths, excluded)

    chosen = direct()
    if chosen:
        return chosen

    for distance in range(1, 100):
        rows = []
        for unit in units:
            chain = [int(part) for part in unit["path"].split("/") if part]
            if distance < len(chain):
                rows.extend(heads_by_unit.get(chain[-1 - distance], []))
        chosen = _pick_basis(rows, paths, excluded)
        if chosen:
            return chosen

    return {person.pk: ((_BASIS_RANK["manage"], ""), "manage", None)
            for person in admin_users if person.pk not in excluded}


def eligible_with_basis(employee, *, author=None, allowed_states=("active", "blocked")):
    """Получатели отчёта: пользователь, основание и узел; политика состояний — внутри уровней."""
    index = _recipient_index(None if allowed_states is None else frozenset(allowed_states))
    chosen = _eligible_with_basis(index, employee.pk, getattr(author, "pk", None))
    users_by_id = index[4]
    rows = [
        {"user": users_by_id[user_id], "basis": basis, "unit_id": unit_id}
        for user_id, (_key, basis, unit_id) in chosen.items() if user_id in users_by_id
    ]
    return sorted(rows, key=lambda row: (row["user"].full_name, row["user"].pk))


def eligible_with_basis_many(employee_ids, *, allowed_states=("active", "blocked")):
    """То же для набора сотрудников одним индексом: `{employee_id: [получатели]}`."""
    index = _recipient_index(None if allowed_states is None else frozenset(allowed_states))
    users_by_id = index[4]
    result = {}
    for employee_id in {int(pk) for pk in employee_ids}:
        chosen = _eligible_with_basis(index, employee_id, None)
        result[employee_id] = sorted(
            [{"user": users_by_id[user_id], "basis": basis, "unit_id": unit_id}
             for user_id, (_key, basis, unit_id) in chosen.items() if user_id in users_by_id],
            key=lambda row: (row["user"].full_name, row["user"].pk))
    return result
