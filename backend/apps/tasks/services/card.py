"""Части карточки задачи (PLAN-014, T-14014)."""
from django.utils.html import format_html
from django.db.models import Q

from apps.core import extensions
from apps.tasks.services import list as task_list


def visible_relations(viewer, task):
    """Доступный родитель и доступные непосредственные подзадачи."""
    related = task_list._base(viewer).filter(Q(pk=task.parent_id) | Q(parent_id=task.pk)).order_by("pk")
    parent = None
    children = []
    for related_task in related:
        if related_task.pk == task.parent_id:
            parent = related_task
        else:
            children.append(related_task)
    return parent, children


def card_parts(request, task) -> list:
    ref = extensions.TaskRef(number=task.pk, deleted=task.deleted_at is not None)
    found = []
    for factory in extensions.registered("task_card_parts"):
        try:
            records = factory()
        except Exception:  # noqa: BLE001 — чужая регистрация не роняет карточку
            continue
        for record in sorted(records, key=lambda item: item.order):
            try:
                html = record.render(request, ref)
            except Exception:  # noqa: BLE001
                continue
            if html:
                found.append(format_html('<div data-card-part="{}">{}</div>', record.key, html))
    return found
