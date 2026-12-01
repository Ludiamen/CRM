---
id: PLAN-020
вид: план
статус: утверждён
версия: 2
зависит_от: SPEC-020, CONST
основан_на: SPEC-020 sha256:0a4b6fbc0bfbd5fd9f1d625cc9a12d6a59689a07a55a051f0f711c39d3386b53
подпись: Максим | 2026-12-01T13:04+03:00 | sha256:98b6f49f5415b4bcc32e76f90ef43b4a676700635521ed5006084aae5404c55b
---

# План среза 020: отчёты по эффективности

**Цель:** реализовать CAP-48 по SPEC-020 в `apps.tasks` без новых миграций
и без изменения задач и учёта времени.

**Архитектура:** отчёт — чистая функция чтения текущих полей задачи.
`services/reports.py` считает период, область сотрудников и агрегаты
постоянным числом запросов; представление отдаёт страницу, CSV и печатный вид.
Завершённые отбираются по дате завершения в периоде, «в работе»
и «просроченные» — по текущему состоянию на сегодня. История изменений
не реконструируется: это ограничение SPEC-020, а не скрытая ошибка.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright.
Новых зависимостей и таблиц нет.

## Общий протокол

- Доступ — право `tasks.use`; область строк — роль смотрящего:
  сотрудник — он сам, руководитель и заместитель — `structure.managed_units`
  и вложенные узлы плюс он сам, администратор портала —
  `roles.is_active_admin`. Уволенные исключаются. Параметра «сотрудник» нет:
  строки строятся из области, чужие данные запросить нельзя.
- Сервис только читает. Ни один путь отчёта не пишет аудит, уведомления,
  ленту и события шины; тест это фиксирует для страницы, CSV и печати.
- Москва: границы периода и сегодняшняя дата — `Europe/Moscow`; дата формы —
  только портальный виджет (`PortalDateInput`/`data-datefield-input`),
  нативный `input[type=date]` запрещён тестом `test_date_field`.
- Этапы последовательны: RED → реализация → GREEN → независимое ревью →
  коммит. Прогоны БД — под общей блокировкой; долгие — через
  `systemd-run --user` со статусом, логом и кодом выхода.

## 1. Период, область и агрегаты — FR-969…974, FR-977, FR-978, NFR-764

- `backend/apps/tasks/services/reports.py`:
  `ReportError(code, field, message)`, `ReportPeriod(kind, date_from,
  date_to)`, `period_from_params(params, now=None)`,
  `scope_users(viewer)`, `efficiency(completed, in_progress, overdue)`,
  `build(viewer, params, now=None)`, `export(viewer, params, now=None)`,
  `filename(period)`.
- Период: `day` — выбранная дата, `week` — с понедельника, `month` — с
  первого дня; `date_from`/`date_to` включительно, `start`/`end` —
  московские границы `[start, end)`. Дата по умолчанию — сегодня по Москве;
  кривая дата — `ReportError` с кодом `report_period_date`.
- Область: `scope_users` возвращает действующих (`UserState.ACTIVE`)
  сотрудников; администратор — все, иначе `{viewer} ∪ subtree_member_ids(
  managed_units(viewer))`. Само право `tasks.use` проверяет представление,
  сервис область не расширяет.
- Счётчики по исполнителю, один агрегат по задачам области
  (`deleted_at IS NULL`):
  завершённые — `completed_at ∈ [start, end)`; открытые —
  `completed_at IS NULL`; просроченные — открытые и `deadline < today`;
  в работе — открытые и (`deadline IS NULL OR deadline >= today`).
  Группы не пересекаются. Период влияет только на завершённых; открытые
  считаются по текущим полям на сегодня. Задача, завершённая в периоде
  и затем возвращённая в работу, сейчас открыта и завершённой не считается.
- Второй агрегат по завершённым в периоде: план — сумма `planned_minutes`
  при `tracking_enabled`, `plan_defined` — есть ли хотя бы одно значение,
  среднее — `Avg(completed_at − created_at)`.
- Третий агрегат: факт — `TimeEntry` завершённых задач с
  `ended_at IS NOT NULL` и `tracking_enabled`, сумма по исполнителю задачи;
  записи потерявших доступ входят, скрытые выключенным признаком — нет.
- Строка: `user_id`, `full_name`, `completed`, `in_progress`, `overdue`,
  `efficiency` (целое 0…100 или `None`), `avg_minutes` (вниз до минуты или
  `None`), `planned_minutes`, `fact_minutes`, `plan_defined`. Строки — только
  сотрудники с суммой трёх счётчиков больше нуля, порядок — имя, затем pk.
- Эффективность — `(200 × completed + denominator) // (2 × denominator)`
  при `denominator = completed + in_progress + overdue`; это ровно
  «0,5 вверх» без банковского округления; ноль в знаменателе — `None`.
  Например, 1/8 → 13 %, 5/8 → 63 %, 1/2 → 50 %.
- RED → GREEN: `tests/test_task_report_service.py` —
  `test_period_day_week_month_moscow_boundaries`,
  `test_invalid_period_date_rejected`, `test_completed_by_completion_date_only`,
  `test_completed_at_end_boundary_goes_to_next_period`,
  `test_open_groups_disjoint_and_current_state`,
  `test_deadline_today_not_overdue`,
  `test_reopened_task_uses_current_state`,
  `test_deleted_excluded_tracking_off_counts_but_not_sums`,
  `test_plan_missing_and_fact_includes_all_entries`,
  `test_fact_includes_lost_access_authors` (прямая запись `TimeEntry`
  потерявшего доступ сотрудника),
  `test_average_duration_floor_minutes`,
  `test_efficiency_half_up_and_no_data`,
  `test_rows_only_employees_with_tasks`,
  `test_scope_employee_manager_admin_active_only`,
  `test_query_count_constant_for_five_and_fifty_users`.
- Ворота: сервисные тесты, `tests/test_tasks_access.py`,
  `tests/test_org_structure.py`, `tests/test_permissions.py`;
  `manage.py makemigrations tasks --check --dry-run` (миграций нет).

## 2. Страница, CSV и печать — FR-969…976, NFR-765, NFR-766

- `backend/apps/tasks/views/reports.py`: `report_page` и `report_export`
  с `@require_permission("tasks.use")` и `@require_GET`; ошибка периода —
  400 с кодом `report_period_date`, без трассировки. Контекст: период,
  строки, `has_data`, ссылка на CSV с теми же параметрами.
- `backend/apps/tasks/urls.py`: `/tasks/reports/` (`name="report"`) и
  `/tasks/reports/export.csv` (`name="report_export"`); префикс `reports/`
  не пересекается с `tasks/<int:task_id>/`.
- `backend/templates/tasks/reports/page.html`: форма периода
  (`day|week|month`, дата через `data-datefield-input`), заголовок периода
  по Москве, таблица `data-report-row` с `data-user-id` и числовыми
  `data-*`, пустое состояние «нет данных», ссылка «Скачать CSV».
  Ссылка «Отчёты» в `backend/templates/tasks/page.html`.
- `backend/static/tasks/tasks.css`: правила `@media print` для
  `[data-task-report]` — скрыть меню, форму, ссылки и кнопки, оставить
  таблицу и заголовок; внешний файл, встроенных `<style>` нет.
- CSV: `csv.writer`, `text/csv; charset=utf-8`, имя
  `task-efficiency-YYYY-MM-DD.csv`; колонки «Сотрудник;Завершено;
  В работе;Просрочено;Эффективность;Среднее время, мин;План, мин;
  Факт, мин;План задан». Те же строки, что экран; названий задач,
  заметок, e-mail и телефонов нет. Текстовые ячейки проходят через
  `_csv_cell` по правилу `FORMULA_START` из
  `backend/apps/core/services/audit_search.py:38`: апостроф перед `=`, `+`,
  `-`, `@`, табуляцией и возвратом каретки; кавычки `csv` от формул
  не защищают.
- RED → GREEN: `tests/test_task_report_views.py` —
  `test_employee_sees_only_own_row`, `test_manager_and_admin_scope`,
  `test_period_form_changes_selection`, `test_invalid_date_is_400`,
  `test_csv_matches_screen_and_has_no_titles_or_notes`,
  `test_csv_escapes_formula_prefixes` (имя `=1+1`, `+7…`, `-x`, `@x`,
  табуляция и возврат каретки; в ячейке апостроф, таблица не исполняет),
  `test_print_styles_hide_controls`, `test_page_has_no_task_titles_or_notes`,
  `test_requires_tasks_use`,
  `test_report_creates_no_audit_notifications_or_bus_events` (страница,
  CSV и печать).
- Ворота: тесты отчёта, `tests/test_tasks_list.py`,
  `tests/test_task_time_views.py`, `tests/test_permissions.py`,
  `tests/test_audit.py`, `tests/test_date_field.py`.

## 3. Браузер, нагрузка и приёмка — FR-969…978, NFR-767

- Playwright `backend/tests/e2e/test_t20_task_reports.py`:
  `test_manager_sees_own_unit_and_switches_period` (две недели дают разные
  числа завершённых), `test_employee_sees_only_self`,
  `test_csv_download_matches_screen`,
  `test_print_media_hides_controls_and_keeps_numbers`.
- Замер NFR-767: синтетика 30 000 задач и записи времени в периоде,
  замер `build` на стенде разработки до и после прогрева; протокол и числа —
  в `specs/020-task-reports/acceptance.md`. Тест числа запросов не зависит
  от числа сотрудников (этап 1); тайминг в автотестах не проверяется.
- Полный серверный прогон, браузеры Chromium/Firefox/Edge/Яндекс,
  отчёт приёмки с таблицей `FR → T → тест → пункт приёмки`, ограничения.
- Ворота: целевые модули, полный прогон, Playwright, `tools/sdd.py проверить`,
  `python3 -m unittest discover -s tools -p "test_*.py"`; ревью и коммит.
