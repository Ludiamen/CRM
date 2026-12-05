"""Фильтры шаблонов: «было / стало» журнала и значения настроек в человеческом виде (T-248).

Названия живут в `services/audit_labels.py` (общие для страницы и выгрузки CSV); здесь — только фильтры.
"""
from django import template
from django.utils.html import format_html

from apps.core.services import audit_labels, audit_search

register = template.Library()


@register.simple_tag(takes_context=True)
def top_bar_item(context, item):
    """Выводит элемент точки `top_bar_items`: его шаблон с контекстом страницы и контекстом элемента."""
    values = {**context.flatten(), **item["context"]}
    return context.template.engine.get_template(item["template"]).render(context.new(values))


@register.filter
def pairs(value):
    """Словарь «было» или «стало» — список (название поля, значение) для вывода."""
    return audit_labels.pairs(value)


@register.filter
def get_item(mapping, key):
    """Значение словаря по ключу из переменной шаблона; нет ключа — пустая строка."""
    return (mapping or {}).get(key, "") if hasattr(mapping, "get") else ""


@register.filter
def ru_date(value):
    """Дата строкой ДД.ММ.ГГГГ: ISO или уже русский формат; неразборное — как есть."""
    from apps.core.widgets import parse_date

    parsed = parse_date(str(value or ""))
    return parsed.strftime("%d.%m.%Y") if parsed else value


@register.filter
def action_title(code):
    """Русское название события журнала; незнакомый код показывается как есть."""
    return audit_search.ACTION_TITLES.get(code, code)


@register.filter
def side_pairs(event, side):
    """«Было» или «Стало» события: если обе стороны — словари, показываются только изменившиеся поля."""
    return audit_labels.side_pairs(event, side)


@register.filter
def object_label(kind, object_id=""):
    """Вид объекта по-русски: «сотрудник № 1»; незнакомый вид показывается как есть."""
    return audit_labels.object_label(kind, object_id)


@register.simple_tag
def person_name(user):
    """Подпись сотрудника: ФИО; у уволенного — «ФИО (уволен)» в `span[data-dismissed]` (F3 Ф12)."""
    if user is None:
        return ""
    if user.state == "dismissed":
        return format_html('<span data-dismissed="true">{} (уволен)</span>', user.full_name)
    return format_html("{}", user.full_name)
