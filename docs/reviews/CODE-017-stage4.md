---
id: REV-CODE-017-4
вид: отчёт
статус: черновик
версия: 3
проверяет: CODE-017-stage4 sha256:9dd56cfe9a2586adf7449a782d7beaad17b341d1b6e2de7ac924c461c1dd8090
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 017, этап 4 (UI и приёмка, круг 3 — дельта)

Вердикт: **годен** (открытых находок нет).

Модель-ревьюер — `deepseek/deepseek-v4-pro`. Дельта после круга 2: в браузерном тесте
`test_deleted_parent_keeps_child_and_audit` исправлен locator строки журнала — прежний `get_by_text(..., exact=True)`
спотыкался о то, что ячейка «Событие» содержит и подпись, и код события. Новый locator проверен против фактической
разметки журнала. Браузер уже запущен оркестратором; здесь БД/стенд не запускались.

## Проверка нового locator строки журнала

Новый locator (`backend/tests/e2e/test_t17_task_depth.py:119–124`):

```python
admin_page.goto(f"/audit/?action=tasks.subtask_linked&object_id={child_id}")
audit_row = admin_page.locator("#audit-results").get_by_role("row").filter(
    has_text="Подзадача связана с родительской задачей")
expect(audit_row).to_contain_text("tasks.subtask_linked")
expect(audit_row).to_contain_text(f"связь подзадачи № {child_id}")
```

Сверено с разметкой журнала (`backend/templates/audit/_results.html`):

- Ячейка «Событие» рендерит подпись и код двумя строками — `{{ event.action|action_title }}` и
  `<div class="small text-muted">{{ event.action }}</div>` (`:30`), поэтому exact-совпадение подписи не проходит,
  а `filter(has_text=…)` по подписи находит нужную строку.
- `to_contain_text("tasks.subtask_linked")` — код действия присутствует в той же ячейке.
- `to_contain_text(f"связь подзадачи № {child_id}")` — «Объект» рендерится фильтром
  `object_label` (`:31`), который возвращает ровно `f"{title} № {object_id}"`
  (`backend/apps/core/services/audit_labels.py:173–176`), где `title` для `tasks.subtask_link` — «связь подзадачи»
  (зарегистрировано в этапе 3). Формат совпадает с утверждением.

Фильтр `action=tasks.subtask_linked&object_id={child_id}` оставляет одну строку для единственного события связи
ребёнка, поэтому строгий режим Playwright (ровно один элемент) выполняется.

## Неизменное

Находок предыдущих кругов нет. Ранее подтверждённые пункты (невидимые связи, CSRF, обычный/HTMX, приёмка,
форма подзадачи, включение `new.html` в отпечаток) остаются в силе. Прогон Chromium: два сценария прошли, третий
дошёл до фактической строки аудита — расхождение было только в exact-тексте ячейки, что исправлено этим locator.

## Ворота и механическая проверка

- Отпечаток пересчитан по той же методике (шесть изменённых файлов + четыре новых, включая `new.html` и обновлённый
  e2e-тест): `sha256:9dd56cfe9a2586adf7449a782d7beaad17b341d1b6e2de7ac924c461c1dd8090` — значение во frontmatter.
- `python3 tools/sdd.py проверить`: 204 документа, 0 ошибок, 0 предупреждений.
- `python3 -m unittest discover -s tools -p "test_*.py"`: 176 тестов, OK.

## Что не проверялось

БД и стенд не запускались (прогон — оркестратор); здесь выполнена только статическая сверка locator с разметкой
журнала. 360 px, клавиатурная навигация и нагрузка — не проверялись.

Путь отчёта: `docs/reviews/CODE-017-stage4.md`. Вердикт: **годен**. Открытых находок: высокая — 0,
средняя — 0, низкая — 0; всего 0.
