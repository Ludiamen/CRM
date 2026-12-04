"""Допустимые согласующие отсутствия (SPEC-025, FR-1042).

Правило: исключения применяются на каждом уровне до проверки пустоты.
Прямые узлы сотрудника -> ближайший вышестоящий уровень по каждой ветке ->
держатели `org.manage`. Сотрудник и автор заявки не согласуют себя.
"""
from apps.core.services import permissions
from apps.org.models import Membership, Unit
from django.contrib.auth import get_user_model


def _heads_query():
    return (Membership.objects.filter(mark__in=(Membership.Mark.HEAD, Membership.Mark.DEPUTY))
            .exclude(user__state="dismissed").select_related("user"))


def _unit_paths(employee):
    return list(Unit.objects.filter(memberships__user=employee).values("pk", "path"))


def _chain(path):
    return [int(part) for part in path.split("/") if part]


def eligible_approvers(employee, *, author=None, on_date=None):
    """Список пользователей, которые вправе решить заявку; пустой список — решать некому."""
    excluded = {employee.pk}
    if author is not None:
        excluded.add(author.pk)

    units = _unit_paths(employee)
    heads = list(_heads_query())
    by_unit: dict[int, list] = {}
    for row in heads:
        by_unit.setdefault(row.unit_id, []).append(row.user)

    def collect(unit_id):
        return [person for person in by_unit.get(unit_id, []) if person.pk not in excluded
                and person.state != "dismissed"]

    direct = []
    for unit in units:
        direct.extend(collect(unit["pk"]))
    if direct:
        return sorted({person.pk: person for person in direct}.values(),
                      key=lambda person: (person.full_name, person.pk))

    # Вышестоящие уровни: расстояние от прямого узла, объединение ветвей на одном уровне.
    for distance in range(1, 100):
        level = []
        for unit in units:
            chain = _chain(unit["path"])
            if distance < len(chain):
                level.extend(collect(chain[-1 - distance]))
        if level:
            return sorted({person.pk: person for person in level}.values(),
                          key=lambda person: (person.full_name, person.pk))

    User = get_user_model()
    admins = (User.objects.filter(roles__permissions__code="org.manage",
                                  state__in=("active", "blocked"))
              .exclude(pk__in=excluded).distinct())
    return sorted(admins, key=lambda person: (person.full_name, person.pk))


def can_decide(actor, absence):
    """Входит ли `actor` в текущий допустимый набор заявки."""
    return any(person.pk == actor.pk for person in eligible_approvers(absence.user, author=absence.author))


def is_manager_of(actor, employee):
    """Руководитель или заместитель любого узла, где состоит сотрудник."""
    from apps.org.services import structure

    if getattr(actor, "state", None) == "dismissed":
        return False
    return bool(structure.managed_units(actor) & {unit.id for unit in structure.units_of(employee)})


def can_create_for(actor, employee):
    """Сотрудник, руководитель/заместитель узла или администратор."""
    return (actor.pk == employee.pk or is_manager_of(actor, employee)
            or permissions.has_permission(actor, "org.manage"))
