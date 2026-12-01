---
id: TASKS-020
вид: задачи
статус: утверждён
версия: 2
зависит_от: PLAN-020
основан_на: PLAN-020 sha256:98b6f49f5415b4bcc32e76f90ef43b4a676700635521ed5006084aae5404c55b
подпись: Максим | 2026-12-01T13:04+03:00 | sha256:07278c0e74dd853038d6b51e1cb12304ab4acd2a43f9178f12031474559b5df3
---

# Задачи среза 020: отчёты по эффективности

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общей блокировкой `../crm-work/slice005/stage2/test.lock`;
долгие — через `systemd-run --user` со статусом, логом и кодом выхода.
Сброс стенда — только по решению владельца. Данные синтетические, секреты `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <файлы относительно backend/> -q`.
RED фиксируется как падение именно ожидаемого поведения (нет модуля, нет поля,
неверный исход), а не синтаксическая ошибка.

## Этап 1. Период, область и агрегаты

- [ ] T-20001 [code] `backend/apps/tasks/services/reports.py`: `ReportError`, `ReportPeriod(kind, date_from, date_to)`, `period_from_params(params, now=None)` (день/неделя с понедельника/месяц, московские границы `[start, end)`, дата по умолчанию — сегодня, кривая дата — `report_period_date`), `scope_users(viewer)` (сотрудник — себя, руководитель — `structure.managed_units` и вложенные плюс себя, администратор — всех, только `UserState.ACTIVE`). `tests/test_task_report_service.py`: `test_period_day_week_month_moscow_boundaries`, `test_completed_at_end_boundary_goes_to_next_period`, `test_invalid_period_date_rejected`, `test_scope_employee_manager_admin_active_only` — (FR-971 / FR-972 / FR-973 / NFR-764).
- [ ] T-20002 [code] Агрегаты в `services/reports.py`: счётчики по исполнителю (`deleted_at IS NULL`; завершённые `completed_at ∈ [start, end)`; открытые `completed_at IS NULL`; просроченные — открытые и `deadline < today`; в работе — открытые и `deadline IS NULL OR deadline >= today`; группы не пересекаются), план и `plan_defined` завершённых при `tracking_enabled`, среднее `Avg(completed_at − created_at)`, факт по `TimeEntry` завершённых задач с `ended_at IS NOT NULL` и `tracking_enabled`. Строка: `user_id`, `full_name`, `completed`, `in_progress`, `overdue`, `efficiency`, `avg_minutes`, `planned_minutes`, `fact_minutes`, `plan_defined`; строки только с ненулевой суммой счётчиков; удалённые исключены; выключенный учёт оставляет задачу в счётчиках, но не в суммах; записи потерявших доступ входят в факт; эффективность — чистая функция `efficiency(completed, in_progress, overdue)` с формулой `(200 × completed + denominator) // (2 × denominator)`, ноль в знаменателе — `None`. `tests/test_task_report_service.py`: `test_completed_by_completion_date_only`, `test_open_groups_disjoint_and_current_state`, `test_deadline_today_not_overdue`, `test_reopened_task_uses_current_state`, `test_deleted_excluded_tracking_off_counts_but_not_sums`, `test_plan_missing_and_fact_includes_all_entries`, `test_fact_includes_lost_access_authors`, `test_average_duration_floor_minutes`, `test_efficiency_half_up_and_no_data`, `test_rows_only_employees_with_tasks`, `test_query_count_constant_for_five_and_fifty_users` — (FR-969 / FR-970 / FR-974 / FR-977 / FR-978 / NFR-764).
- [ ] T-20003 [arch] Ворота: `tests/test_task_report_service.py tests/test_tasks_access.py tests/test_org_structure.py tests/test_permissions.py`; `manage.py makemigrations tasks --check --dry-run`; ревью и коммит — (FR-969…974 / FR-977 / FR-978 / NFR-764).

## Этап 2. Страница, CSV и печать

- [ ] T-20004 [code] `backend/apps/tasks/views/reports.py` и `urls.py`: `/tasks/reports/` (`report`) и `/tasks/reports/export.csv` (`report_export`); `@require_permission("tasks.use")`, `@require_GET`; кривая дата — 400 `report_period_date`; контекст периода и строк. `tests/test_task_report_views.py`: `test_employee_sees_only_own_row`, `test_manager_and_admin_scope`, `test_period_form_changes_selection`, `test_invalid_date_is_400`, `test_requires_tasks_use` — (FR-969 / FR-972 / FR-973 / NFR-765).
- [ ] T-20005 [code] `backend/templates/tasks/reports/page.html`, ссылка «Отчёты» в `backend/templates/tasks/page.html`, правила `@media print` в `backend/static/tasks/tasks.css`: форма периода с `data-datefield-input`, заголовок периода по Москве, таблица `data-report-row` с `data-user-id` и числовыми `data-*`, формат среднего «Чч Ммин»/«Ммин», «нет данных» при пустой выборке, «план не задан». `tests/test_task_report_views.py`: `test_print_styles_hide_controls`, `test_page_has_no_task_titles_or_notes`, `test_report_creates_no_audit_notifications_or_bus_events` (страница, CSV и печать) — (FR-969…978 / NFR-766).
- [ ] T-20006 [code] CSV в `reports.py`: `csv.writer`, `text/csv; charset=utf-8`, имя `task-efficiency-YYYY-MM-DD.csv`, колонки «Сотрудник;Завершено;В работе;Просрочено;Эффективность;Среднее время, мин;План, мин;Факт, мин;План задан»; те же строки и область, без названий задач, заметок, e-mail и телефонов. `_csv_cell` по правилу `FORMULA_START` (`backend/apps/core/services/audit_search.py:38`) ставит апостроф перед `=`, `+`, `-`, `@`, табуляцией и возвратом каретки. `tests/test_task_report_views.py`: `test_csv_matches_screen_and_has_no_titles_or_notes`, `test_csv_escapes_formula_prefixes` — (FR-975).
- [ ] T-20007 [arch] Ворота: `tests/test_task_report_views.py tests/test_tasks_list.py tests/test_task_time_views.py tests/test_permissions.py tests/test_audit.py tests/test_date_field.py`; ревью и коммит — (FR-969…976 / NFR-765 / NFR-766).

## Этап 3. Браузер, нагрузка и приёмка

- [ ] T-20008 [code] Playwright `backend/tests/e2e/test_t20_task_reports.py`: `test_manager_sees_own_unit_and_switches_period` (две недели дают разные числа завершённых), `test_employee_sees_only_self`, `test_csv_download_matches_screen`, `test_print_media_hides_controls_and_keeps_numbers` — (FR-969…975).
- [ ] T-20009 [arch] Замер NFR-767: синтетика 30 000 задач и записи времени в периоде; `build` до и после прогрева на стенде разработки; протокол, числа и машина — в `specs/020-task-reports/acceptance.md`; тайминг не в автотестах — (NFR-767).
- [ ] T-20010 [arch] Ворота: целевые модули, полный серверный прогон, Playwright на стенде, `python3 tools/sdd.py проверить`, `python3 -m unittest discover -s tools -p "test_*.py"`; отчёт приёмки с таблицей `FR → T → тест → пункт приёмки`, версии браузеров, логи и ограничения; ревью и коммит — (FR-969…978 / NFR-764…767).
