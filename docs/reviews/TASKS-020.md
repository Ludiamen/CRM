---
id: REV-TASKS-020
вид: отчёт
статус: черновик
версия: 2
проверяет: TASKS-020 sha256:07278c0e74dd853038d6b51e1cb12304ab4acd2a43f9178f12031474559b5df3
исполнитель: openai/gpt-6.1-sol
дата: 2026-12-01
---

# Круг 2 — TASKS-020 v2

Ревьюер: **openai/gpt-6.1-sol**. Вердикт: **годен к подписи**.
Открытых находок: **0 блокирующих / 0 важных / 0 низких**.

## Находка — закрыто/осталось

| Находка | Закрыто/осталось | Где проверено |
|---|---|---|
| T1: ошибки классификации, среза и округления | **Закрыто** | `specs/020-task-reports/tasks.md:24–25`: завершённые `[start,end)`, открытые NULL, срок сегодня не просрочен, текущие поля по решению владельца; чистая `efficiency` и half-up |
| T2: регрессионные пути | **Закрыто** | `tasks.md:26,33`: `tests/test_permissions.py`, `tests/test_task_time_views.py` существуют; остальные регрессионные файлы также проверены |
| T3: отсутствующая CSV-защита | **Закрыто на уровне задачи** | `tasks.md:32`: `_csv_cell`, шесть префиксов по `backend/apps/core/services/audit_search.py:38`, тест `test_csv_escapes_formula_prefixes`; согласовано с FR-975 |
| Нулевая эффективность без выводимой строки | **Подтверждено** | `tasks.md:25`: чистая функция `efficiency(completed, in_progress, overdue)` возвращает None при нуле, проверяется независимо от фильтра строк |
| Основание PLAN-020 | **Совпало после последней правки** | `tasks.md:7` = `python3 tools/sdd.py отпечаток specs/020-task-reports/plan.md` = `sha256:98b6f49f5415b4bcc32e76f90ef43b4a676700635521ed5006084aae5404c55b` |

## Трассировка и проверяемость

Трассировка FR-969…978 и NFR-764…767 сохранена во всех трёх этапах.
Новые существенные сценарии имеют точные планируемые селекторы:

- FR-970 → T-20002 →
  `tests/test_task_report_service.py::test_efficiency_half_up_and_no_data`.
- FR-971/973 → T-20001 →
  `tests/test_task_report_service.py::test_completed_at_end_boundary_goes_to_next_period`.
- FR-971 → T-20002 →
  `tests/test_task_report_service.py::test_open_groups_disjoint_and_current_state`,
  `::test_deadline_today_not_overdue`, `::test_reopened_task_uses_current_state`
  того же файла.
- FR-975 → T-20006 →
  `tests/test_task_report_views.py::test_csv_escapes_formula_prefixes`.
- FR-976 → T-20005 →
  `tests/test_task_report_views.py::test_report_creates_no_audit_notifications_or_bus_events`
  явно охватывает страницу, CSV и печать.

Не осталось `as_of`, Python `round`, ошибочных регрессионных путей или
требования восстановить состояние на последний день прошлого периода.
Смена периода должна менять завершённые, а не открытые; браузерная задача
T-20008 теперь прямо говорит о разных числах завершённых.
Этапы, полный прогон, четыре браузера, нагрузочный замер и таблица приёмки
сохранены. Новых находок нет.

## Ворота, ограничения и дельта

SDD: **237 документов, 40 ожидаемых ошибок только зависимостей REF-SRC /
REF-MOD-TASKS, 0 предупреждений**. Тесты инструментов — **176 OK**.
Отпечатки TASKS/PLAN/SPEC пересчитаны после последнего сообщения автора,
обе связи `основан_на` совпали.

Новые селекторы — обязательства будущей реализации, не уже прошедшие тесты.
Docker, БД, браузеры и нагрузка не запускались. Отчёт v2 закрывает T1–T3
и учитывает чистую функцию эффективности. Проверяемые документы, код,
статусы и подписи не изменены. Ниже сохранена история первого круга;
её вердикт больше не действует.

## История: круг 1 — TASKS-020 v1

Вердикт: **вернуть на доработку**. Находки: блокирующих 0, важных 3,
низких 0. Трассировка всех десяти FR присутствует; отпечаток основания верен,
но задачи наследуют ошибки расчёта и несуществующие регрессионные пути.

## Находки и сверка

| Строка/утверждение | Где проверено | Вердикт | Поправка |
|---|---|---|---|
| **T1, важная.** `specs/020-task-reports/tasks.md:24–25`: условия среза и агрегатов повторяют ошибки плана | REV-PLAN-020 P1–P4; SPEC-020:39–52,74–78,121–123; `backend/apps/tasks/services/tasks.py:255` | Ошибочная классификация закрепляется задачей | После решения исторической семантики исправить календарную дату/временную границу и непересечение; явно включить в тесты срок на последнем дне, завершение ровно `now/end`, повторное открытие после периода и half-up 12,5 % |
| **T2, важная.** `:26,33`: `tests/test_core_roles.py`, `tests/test_tasks_time_views.py` | Таких файлов нет; существуют `backend/tests/test_permissions.py` и `backend/tests/test_task_time_views.py`; `deploy/run-tests.sh:14` передаёт пути прямо в pytest | Ошибка сбора вместо проверки | Исправить оба пути и PLAN-020. `test_permissions.py` действительно содержит проверки ролей, а не только похожее название |
| **T3, важная.** `:32`: CSV через `csv.writer` без задачи/теста защиты имени от формул | PLAN-020 P6; `backend/apps/core/models/accounts.py:30`; `backend/apps/core/services/accounts.py:158–168` | Не закрыт риск вывода управляемого текста в CSV | Добавить безопасное кодирование текстовой ячейки и точный негативный тест формульных/управляющих префиксов; синхронизировать план |
| `:7`: `основан_на` PLAN-020 | `python3 tools/sdd.py отпечаток specs/020-task-reports/plan.md` | Полное совпадение `5235ecc7353c8fb5279771499b82f79e85e0f53740642b395d633016215eee81` | Не является находкой; после изменения тела плана пересчитать |
| `:12–20`: RED/GREEN, блокировка, команды | `deploy/docker-compose.yml:401–440`; `deploy/run-tests.sh:5–14`; правила проекта | Правильная передача файлов относительно backend напрямую в pytest | Docker не запускался. Нельзя выдавать ошибку несуществующего регрессионного пути за ожидаемый RED нового поведения |
| `:31`: `test_page_has_no_task_titles_or_notes` | Список PLAN-020:110–115 | Дополнительный полезный тест, в перечне плана не назван | Дополнение не противоречит FR-974; при обновлении плана синхронизировать перечни |

## Трассировка FR → T → тест

Все имена ниже — **планируемые** функции уровня модуля; файлов отчёта ещё
нет. Полный pytest-селектор получается как указанный путь `::` имя функции.
Их существование/сбор будет доказан только при реализации, не этим ревью.

| FR | Задачи | Основные планируемые тесты |
|---|---|---|
| FR-969 | T-20002, T-20004, T-20005 | `tests/test_task_report_service.py::test_rows_only_employees_with_tasks`; `tests/test_task_report_views.py::test_employee_sees_only_own_row` |
| FR-970 | T-20002 | `tests/test_task_report_service.py::test_efficiency_round_and_no_data` |
| FR-971 | T-20001, T-20002 | `tests/test_task_report_service.py::test_open_groups_disjoint_as_of_period_end`; `::test_current_period_as_of_now`; `::test_completed_by_completion_date_only` |
| FR-972 | T-20001, T-20004 | `tests/test_task_report_service.py::test_scope_employee_manager_admin_active_only`; `tests/test_task_report_views.py::test_manager_and_admin_scope` |
| FR-973 | T-20001, T-20004 | `tests/test_task_report_service.py::test_period_day_week_month_moscow_boundaries`; `tests/test_task_report_views.py::test_period_form_changes_selection` |
| FR-974 | T-20002, T-20005 | `tests/test_task_report_service.py::test_deleted_excluded_tracking_off_counts_but_not_sums`; `::test_fact_includes_lost_access_authors`; `tests/test_task_report_views.py::test_page_has_no_task_titles_or_notes` |
| FR-975 | T-20005, T-20006, T-20008 | `tests/test_task_report_views.py::test_csv_matches_screen_and_has_no_titles_or_notes`; `tests/e2e/test_t20_task_reports.py::test_print_media_hides_controls_and_keeps_numbers` |
| FR-976 | T-20005 | `tests/test_task_report_views.py::test_report_creates_no_audit_notifications_or_bus_events` |
| FR-977 | T-20002, T-20005 | `tests/test_task_report_service.py::test_average_duration_floor_minutes`; формат отображения закреплён в T-20005 |
| FR-978 | T-20002 | `tests/test_task_report_service.py::test_plan_missing_and_fact_includes_all_entries`; `::test_fact_includes_lost_access_authors` |

NFR-764 закрывается T-20002 и `test_query_count_constant_for_five_and_fifty_users`;
NFR-765 — T-20004 / `test_requires_tasks_use`; NFR-766 — T-20005 /
`test_report_creates_no_audit_notifications_or_bus_events`; NFR-767 —
T-20009 с протоколом замера. Три этапа включают целевые тесты, ревью, коммиты,
полный серверный прогон, четыре браузера и отчёт приёмки. Новых миграций
задачи не требуют. Для теста отсутствия побочных эффектов нужно охватить
и страницу, и CSV, и печатное чтение, не только HTML-страницу.

## Ворота, ограничения и дельта

- SDD до новых отчётов: 234 документа, 40 ошибок только ожидаемых зависимостей
  REF-SRC / REF-MOD-TASKS, предупреждений 0.
- `python3 -m unittest discover -s tools -p "test_*.py"`: **176 OK**.
- После создания отчётов: **237 документов, те же 40 ожидаемых ошибок,
  0 предупреждений**; `git diff --check` по отчётам чист, отпечатки совпали.
- Отпечаток TASKS-020 и основание проверены командами `tools/sdd.py отпечаток`.
- Новый отчёт, первого круга. Перечитаны окончательные SPEC-020/PLAN-020
  после всех сообщений автора; изменение frontmatter плана не меняет его
  отпечатка тела.
- Docker, PostgreSQL, браузер, нагрузка и мутации кода не запускались:
  ревью документации до реализации, явный запрет тестов БД в задании.
  Существующие тесты проверены статически, новые — как обязательства плана.
- Код, задачи, статусы и подписи не изменялись. Правки выполнены только
  в `docs/reviews/`; подпись остаётся за владельцем.
