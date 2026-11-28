"""Запрет удаления узла структуры с событиями встреч (PLAN-016, T-16004).

Точка `unit_usage`: возвращает причину, если у календаря узла есть хотя бы одно событие (в том числе
отменённое — оно хранится для истории и ссылок).
"""


def unit_usage(unit_id: int) -> str:
    from .models import Event

    if Event.objects.filter(calendar__kind="unit", calendar__owner_unit_id=unit_id).exists():
        return "в календаре узла есть встречи"
    return ""
