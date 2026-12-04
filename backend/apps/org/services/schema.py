"""Раскладка схемы структуры для чтения (SPEC-026, FR-1055…FR-1057)."""
from apps.org.models import Membership, Unit

CARD_WIDTH = 260
CARD_HEIGHT = 176
H_GAP = 32
V_GAP = 56


def build() -> dict:
    """Узлы с координатами, карточками и плоским списком людей для локального поиска.

    Два запроса: все узлы и все членства; раскладка и счётчики считаются в памяти.
    """
    units = list(Unit.objects.order_by("path"))
    memberships = list(Membership.objects.select_related("user").exclude(user__state="dismissed"))
    by_unit: dict[int, list] = {}
    people = []
    for row in memberships:
        by_unit.setdefault(row.unit_id, []).append(row)
        people.append({"id": row.user_id, "name": row.user.full_name, "unit_id": row.unit_id})
    children: dict[int, list[Unit]] = {}
    root = None
    for unit in units:
        if unit.parent_id is None:
            root = unit
        else:
            children.setdefault(unit.parent_id, []).append(unit)
    positions: dict[int, tuple[int, int]] = {}
    next_x = [0]

    def walk(unit):
        kids = children.get(unit.pk, [])
        if not kids:
            x = next_x[0]
            next_x[0] += CARD_WIDTH + H_GAP
        else:
            xs = [walk(child) for child in kids]
            x = (xs[0] + xs[-1]) // 2
        positions[unit.pk] = (x, (unit.depth - (root.depth if root else 0)) * (CARD_HEIGHT + V_GAP))
        return x

    if root is not None:
        walk(root)

    cards = []
    for unit in units:
        rows = by_unit.get(unit.pk, [])
        heads = [row.user.full_name for row in rows if row.mark == "head"]
        deputies = [row.user.full_name for row in rows if row.mark == "deputy"]
        kids = children.get(unit.pk, [])
        x, y = positions.get(unit.pk, (0, 0))
        cards.append({
            "unit": unit, "parent_id": unit.parent_id, "x": x, "y": y,
            "description": unit.description,
            "heads": sorted(heads), "deputies": sorted(deputies),
            "member_count": len(rows),
            "dept_count": sum(1 for child in kids if child.kind == Unit.Kind.DEPARTMENT),
            "team_count": sum(1 for child in kids if child.kind == Unit.Kind.TEAM),
        })
    axes = []
    card_by_id = {card["unit"].pk: card for card in cards}
    for card in cards:
        parent = card_by_id.get(card["parent_id"])
        if parent is not None:
            axes.append({"x1": parent["x"] + CARD_WIDTH // 2, "y1": parent["y"] + CARD_HEIGHT,
                         "x2": card["x"] + CARD_WIDTH // 2, "y2": card["y"]})
    width = max([card["x"] + CARD_WIDTH for card in cards] or [CARD_WIDTH])
    height = max([card["y"] + CARD_HEIGHT for card in cards] or [CARD_HEIGHT])
    return {"cards": cards, "people": people, "lines": axes, "width": width, "height": height}