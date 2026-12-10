"""Метки интерфейса сервис-деска: цвет плашки критичности (срез 036, FR-1218).

Соответствие «уровень → тон» не зашито в CSS и не зависит от названий:
уровни сортируются по `Priority.order`, тон берётся по месту уровня в ряду.
Так остаётся настройка-без-кода: администратор добавляет или переименовывает
уровни, а плашка продолжает работать.
"""
from django import template
from django.core.cache import cache
from django.db import DatabaseError

from apps.servicedesk.models import Priority

register = template.Library()

CACHE_KEY = "servicedesk:priority-orders"
CACHE_SECONDS = 300
TONES = ("neutral", "info", "warn", "danger")


def _orders() -> tuple[int, ...]:
    try:
        cached = cache.get(CACHE_KEY)
    except DatabaseError:  # кэш недоступен — считаем без него
        cached = None
    if cached is not None:
        return tuple(cached)
    orders = tuple(Priority.objects.filter(archived=False).order_by("order")
                   .values_list("order", flat=True).distinct())
    try:
        cache.set(CACHE_KEY, orders, CACHE_SECONDS)
    except DatabaseError:
        pass
    return orders


@register.filter
def priority_tone(order) -> str:
    """Тон плашки по месту уровня в ряду: первый — neutral, последний — danger."""
    orders = _orders()
    if not orders or order is None:
        return "neutral"
    try:
        index = orders.index(int(order))
    except ValueError:
        return "neutral"
    if len(orders) == 1:
        return "info"
    share = index / (len(orders) - 1)
    if share >= 0.75:
        return "danger"
    if share >= 0.5:
        return "warn"
    if share >= 0.25:
        return "info"
    return "neutral"