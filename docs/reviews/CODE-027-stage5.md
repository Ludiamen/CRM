---
id: REV-CODE-027-stage5
вид: отчёт
статус: черновик
версия: 2
проверяет: рабочее дерево после cf1c9b4 (исправления FR-1096 и NFR-813)
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# Независимая проверка: срез 027, этап 5 — пользовательские поля (круг 2)

## Вердикт: **ПРИНЯТО**

Исправления круга 1 устраняют все существенные находки. FR-1096 и NFR-813 покрыты корректно.

## Судьба находок круга 1

| № | Находка | Статус | Проверка |
|---|---------|--------|----------|
| 1 | FR-1096: карточка показывает пустые поля | **Исправлено** | `backend/templates/core/_custom_fields_display.html:5` добавлено условие `{% if item.value is not None and item.value != "" or item.field.required %}`. Пустые необязательные поля пропускаются; обязательные пустые показываются как "—". Тест `test_empty_optional_field_not_shown_in_card` подтверждает: `data-custom-field="empty_optional"` отсутствует в HTML, но `id_custom_employee_empty_optional` присутствует в форме. |
| 2 | NFR-813: нет теста производительности | **Исправлено** | Тест `test_twenty_fields_two_queries` создаёт 20 полей и проверяет `django_assert_num_queries(2)` для `values_for`. Реализация делает 2 запроса (один для `CustomFieldValue`, один для `CustomField`), что соответствует требованию "один дополнительный запрос, не двадцать". |
| 3 | FR-1097: ключ `field_code` в аудите | **Без изменений** | Низкая критичность; не требует исправления. Ключ `field_code` не попадает под `SECRET_FIELDS` (проверено: `SECRET_FIELDS` содержит `code`, но не `field_code`). |

## Проверка исправлений

### 1. FR-1096: пустые поля в карточке ✓

**Шаблон `backend/templates/core/_custom_fields_display.html:5`:**
```django
{% for item in custom_values %}{% if item.value is not None and item.value != "" or item.field.required %}
```

**Логика условия:**
- В Django templates оператор `and` имеет приоритет выше `or`
- Условие читается как: `(item.value is not None and item.value != "") or item.field.required`
- Показывается если: (значение существует и непустое) ИЛИ (поле обязательное)

**Корректность:**
- Пустое необязательное поле (`value=None` или `value=""`, `required=False`) → условие `False` → не показывается ✓
- Пустое обязательное поле (`value=None` или `value=""`, `required=True`) → условие `True` → показывается как "—" ✓
- Непустое поле (любое значение) → условие `True` → показывается ✓
- Булево `False` → `False is not None` (True) и `False != ""` (True) → показывается ✓
- Число `0` → `0 is not None` (True) и `0 != ""` (True) → показывается ✓

**Тест `test_empty_optional_field_not_shown_in_card`:**
- Создаёт необязательное поле `empty_optional` без значения
- Проверяет: `'data-custom-field="empty_optional"' not in html` (поле не в display) ✓
- Проверяет: `'id_custom_employee_empty_optional' in html` (поле в форме редактирования) ✓

**Соответствие spec FR-1096:** "Пустые необязательные поля в карточке не показываются" — выполнено ✓

### 2. NFR-813: тест производительности ✓

**Тест `test_twenty_fields_two_queries`:**
```python
def test_twenty_fields_two_queries(django_assert_num_queries):
    """NFR-813: карточка с 20 полями читает определения и значения двумя запросами."""
    admin = support.make_admin()
    employee = support.make_employee()
    for number in range(20):
        _field(admin, code=f"f{number}", title=f"Поле {number}", kind="text")
    with django_assert_num_queries(2):
        rows = custom_fields.values_for("employee", employee.pk)
    assert len(rows) == 20
```

**Реализация `values_for` (`custom_fields.py:204-208`):**
```python
def values_for(entity: str, object_id: int) -> list[dict]:
    stored = {row.field_id: row.value for row in
              CustomFieldValue.objects.filter(object_type=entity, object_id=object_id)}
    return [{"field": field, "value": stored.get(field.pk)} for field in fields_for(entity)]
```

**Запросы:**
1. `CustomFieldValue.objects.filter(...)` — один запрос для значений
2. `fields_for(entity)` вызывает `CustomField.objects.filter(...).order_by(...)` — один запрос для определений

**Итого:** 2 запроса, что соответствует требованию NFR-813 "один дополнительный запрос к базе, не двадцать" ✓

**Соответствие spec NFR-813:** "Карточка сотрудника и карточка задачи с 20 пользовательскими полями открывается без заметной задержки: один дополнительный запрос к базе, не двадцать" — выполнено ✓

## Отсутствие новых противоречий

1. **Шаблон `_custom_fields_inputs.html` не изменён** — пустые поля остаются в форме редактирования, что правильно (пользователь должен видеть все поля для заполнения).

2. **Логика шаблона не ломает булевы и числовые значения** — `False` и `0` не равны `None` и не равны `""`, поэтому показываются корректно.

3. **Тесты не конфликтуют с существующими** — новые тесты независимы и не изменяют состояние других тестов.

4. **Условие шаблона корректно обрабатывает все типы полей** — text, multiline, number, date, bool, choice.

## Итог

Этап 5 среза 027 полностью соответствует требованиям FR-1094…FR-1097 и NFR-813. Исправления круга 1 устраняют все существенные находки. Код готов к приёмке.
