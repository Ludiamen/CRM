---
id: ACCEPT-020
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-020, PLAN-020, TASKS-020
исполнитель: DeepSeek Flash (оркестратор)
дата: 2026-12-01
---

# Приёмка среза 020: отчёты по эффективности (CAP-48)

Дата: 2026-12-01. Документы: SPEC-020 v3, PLAN-020 v2, TASKS-020 v2.

## Трассировка

| FR | Требование | Задача | Тест | Пункт приёмки |
|---|---|---|---|---|
| FR-969 | Строки сотрудников с показателями | T-20002, T-20004, T-20008 | `test_rows_only_employees_with_tasks`, `test_employee_sees_only_own_row`, E2E manager | 1, 4 |
| FR-970 | Эффективность half-up и «нет данных» | T-20002 | `test_efficiency_half_up_and_no_data` | 2 |
| FR-971 | Завершённые, в работе, просроченные | T-20001, T-20002 | `test_open_groups_disjoint_and_current_state`, `test_deadline_today_not_overdue`, `test_reopened_task_uses_current_state` | 2, 3 |
| FR-972 | Область доступа | T-20001, T-20004 | `test_scope_employee_manager_admin_active_only`, `test_manager_and_deputy_see_nested_units`, `test_manager_and_admin_scope`, `test_manager_scope_in_csv` | 1 |
| FR-973 | День, неделя, месяц по Москве | T-20001, T-20004 | `test_period_day_week_month_moscow_boundaries`, `test_completed_at_end_boundary_goes_to_next_period`, `test_period_form_changes_selection` | 3 |
| FR-974 | Удалённые, выключенный учёт, потеря доступа | T-20002, T-20005 | `test_deleted_excluded_tracking_off_counts_but_not_sums`, `test_fact_includes_lost_access_authors`, `test_page_has_no_task_titles_or_notes` | 4, 5 |
| FR-975 | CSV и печать, защита формул | T-20005, T-20006, T-20008 | `test_csv_matches_screen_and_has_no_titles_or_notes`, `test_csv_escapes_formula_prefixes`, E2E CSV/print | 5 |
| FR-976 | Нет побочных эффектов | T-20005 | `test_report_creates_no_audit_notifications_or_bus_events` | 6 |
| FR-977 | Среднее время выполнения | T-20002, T-20005 | `test_average_duration_floor_minutes`, `test_empty_selection_and_average_format` | 4 |
| FR-978 | План и факт по завершённым | T-20002 | `test_plan_missing_and_fact_includes_all_entries`, `test_fact_includes_lost_access_authors` | 4 |
| NFR-764 | Постоянное число запросов | T-20002 | `test_query_count_constant_for_five_and_fifty_users` | 4 |
| NFR-765 | Право `tasks.use` | T-20004 | `test_requires_tasks_use` | 1 |
| NFR-766 | 403 и отсутствие событий | T-20004, T-20005 | `test_requires_tasks_use`, `test_report_creates_no_audit_notifications_or_bus_events` | 5, 6 |
| NFR-767 | Месячный отчёт ≤ 3 с на 30 000 задач | T-20009 | замер ниже | 6 |

## Замер NFR-767

Стенд разработки: `gpgr-Aspire-A515-55`, PostgreSQL 17, Django 5.2.17,
Python 3.12.14, контейнер `standtools` из `crm-portal:local`, 2026-12-01.

Воспроизводимый скрипт и первичный протокол:
`crm-work/slice020/load/measure020.py`, `crm-work/slice020/load/measure020.log`.
Запуск:
`docker compose -p crm -f deploy/docker-compose.yml --profile dev exec -T standtools python manage.py shell < crm-work/slice020/load/measure020.py`.

Синтетика: 30 000 задач одного сотрудника (10 000 завершённых в текущем месяце,
10 000 открытых в сроке, 10 000 просроченных) и 10 000 записей времени по 15 минут;
скрипт проверяет фактические количества перед замером. Период — текущий месяц
по Москве, `reports.build` вызывается целиком:

- строк в отчёте: 1; счётчики 10 000 / 10 000 / 10 000, эффективность 33,
  факт 150 000 минут, среднее 2 880 минут;
- холодный вызов (до прогрева): **0,0648 с**;
- после двух прогревов, три замера: **0,0559 с, 0,0566 с, 0,0560 с**;
- предел NFR-767 — 3 с: выполнен с запасом.

Скрипт удаляет синтетику в `finally`; протокол подтверждает
`tasks=0, users=0` после уборки. Стенд не сбрасывался.

## Браузерная приёмка

`backend/tests/e2e/test_t20_task_reports.py`, по 4 сценария на браузер:

| Браузер | Версия | Результат | Каталог |
|---|---|---|---|
| Chromium | 153.0.8010.12 | 4 passed | `crm-work/slice020/browser/chromium-20261201-155915/` |
| Firefox | 155.0 | 4 passed | `crm-work/slice020/browser/firefox-20261201-160128/` |
| Microsoft Edge | 158.0.4370.33 | 4 passed | `crm-work/slice020/browser/edge-20261201-160417/` |
| Яндекс Браузер | 26.10.0.1890 | 4 passed | `crm-work/slice020/browser/yandex-20261201-160631/` |

Сценарии: область руководителя и смена недели через форму с точными
приращениями завершённых и неизменными открытыми; сотрудник видит только
себя; CSV скачивается и построчно совпадает с экраном по всем девяти
показателям; печатный вид скрывает верхнюю панель, меню, форму и ссылки,
оставляя таблицу с числами. Защита CSV от формул проверяется серверным
`test_csv_escapes_formula_prefixes`.

## Полный серверный прогон

Первый прогон: **5446 прошли, 1 упал, 3 сняты со сбора** (`crm-work/slice020/full.log`).
Упавший тест — прежний дата-зависимый `test_assignee_change_closes_lost_access`
среза 019: таймер запускался по реальным часам до `freeze`, поэтому при прогоне
после 12:03 МСК интервал становился отрицательным. Исправление — `freeze`
перед стартом; изолированно тест зелёный.

Итоговый прогон на исправленном дереве: **5447 прошли, 0 упали,
3 сняты со сбора, 3 предупреждения** (`crm-work/slice020/full2.log`,
1:04:34). Предупреждения — `PytestWarning` о пустом `match` в прежних
тестах SLA, к отчёту не относятся.

## Ограничения

- Отчёт считает по текущим полям: повторное открытие, новый срок и новый
  исполнитель видны как текущие; история не реконструируется (SPEC-020).
- Печатная версия — это тот же адрес с `@media print`; отдельной серверной
  ручки печати нет.
- Стенд не сбрасывался; синтетика NFR-767 удалена после замера.
