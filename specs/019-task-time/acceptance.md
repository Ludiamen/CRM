---
id: ACCEPT-019
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-019, PLAN-019, TASKS-019
---

# Приёмка среза 019: учёт времени и плановые трудозатраты

CAP-101 по ADR-0024. Черновик заполняется по результатам прогонов.

## Серверные проверки

- Этап 1 (T-19001…03): модели `TimeEntry`, `TimerSlot`,
  `TimeClosureRequest`, миграция `0006_task_time.py`, ограничения и уборка;
  10 тестов моделей, `makemigrations --check` чист; принят
  (`docs/reviews/CODE-019-stage1.md`).
- Этап 2 (T-19004…09): сервис `services/time_entries.py`, отзыв доступа
  через сигнал ядра, очередь `tasks_time_closures`, слоты и версия;
  36 сервисных тестов, круги 1–7, принят (`CODE-019-stage2.md`, круг 7 —
  «этап 2 годен»).
- Этап 3 (T-19010…12): матрица гонок `tests/test_task_time_races.py`
  (26 тестов, две транзакции на пару, проверка фактического ожидания),
  агрегаты `tests/test_task_time_aggregate.py` (8 тестов) и список
  без N+1; круги 1–3, принят (`CODE-019-stage3.md`, круг 3 — R1–R4
  закрыты).
- Этап 4 (T-19013…14): интерфейс таймера, записей, плана и подсветки;
  18 серверных тестов `tests/test_task_time_views.py` и 8 браузерных
  сценариев `tests/e2e/test_t19_task_time.py`; ревью
  `docs/reviews/CODE-019-stage4.md`.
- Полный серверный прогон (`crm-work/slice019/full3.log`):
  **5414 прошли, 0 упали, 3 сняты со сбора** за 1:06:45.

## Трассировка FR → задача → тест → пункт приёмки

| FR | Задача | Тесты | Пункт приёмки |
|---|---|---|---|
| FR-960 таймер и ручные записи | T-19004, T-19005 | `test_task_time_service.py::test_start_requires_matching_token`, `test_manual_limits_and_midnight`; `test_task_time_views.py` | 1, 2 |
| FR-961 фактические минуты, полночь, жизненный цикл | T-19004, T-19006 | `test_switch_closes_with_actual_minutes`, `test_short_timer_creates_nothing`; `test_task_time_races.py::test_done_vs_start_both_orders`, `test_delete_vs_start_both_orders` | 1, 2, 3 |
| FR-962 правка/удаление 7 дней, потеря доступа | T-19005, T-19008 | `test_edit_delete_window_days_7_and_8`, `test_edit_delete_hidden_entries_404`; `test_task_time_races.py::test_mass_revocation_*`; E2E `test_manual_edit_delete_window_and_note_only`, `test_access_loss_and_deleted_task_hide_entries` | 3 |
| FR-963 видимость записей и скрытие | T-19005, T-19008 | `test_visible_entries_*`, `test_edit_delete_hidden_entries_404`; `test_task_time_aggregate.py::test_entries_of_lost_access_authors_still_counted` | 3, 4 |
| FR-964 план 0…60000 | T-19008, T-19011 | `test_plan_and_toggle_audit`, `test_summary_math_and_zero_plan`; E2E `test_plan_bounds_and_overrun_without_side_effects` | 2, 4 |
| FR-965 выключение учёта | T-19008 | `test_toggle_off_closes_and_hides_in_one_transaction`, `test_toggle_off_stops_task_timers_only`; `test_task_time_races.py::test_toggle_off_vs_uncommitted_start`; E2E `test_toggle_hides_fact_stops_task_timers_and_restores` | 4 |
| FR-966 подсветка превышения | T-19011, T-19013 | `test_list_overrun_no_n_plus_one`, `test_list_hidden_time_not_marked_overrun`; E2E `test_plan_bounds_and_overrun_without_side_effects` | 2, 4 |
| FR-967 карточка: план, факт, остаток, записи | T-19011, T-19013 | `test_summary_math_and_zero_plan`, `test_sum_with_several_members_not_doubled`, `test_entry_rows_show_author_and_edit_only_owner`; E2E `test_two_employees_independent_timers` | 1, 4 |
| FR-968 журнал без заметки и названия | T-19008, T-19013 | `test_audit_shape_no_note`, `test_note_absent_from_audit_feed_bus_and_csv`, `test_audit_view_without_task_access_shows_metadata_only`, `test_without_audit_view_no_journal_or_csv` | 3, 4 |

## Браузерная приёмка

`backend/tests/e2e/test_t19_task_time.py`, восемь сценариев T-19014:
независимые таймеры двух сотрудников; переключение и устаревшая вкладка;
полночь и короткий стоп; ручная правка/удаление, окно 7 дней и заметка
таймера; потеря доступа и удалённая задача; границы плана и превышение;
выключение и возврат; родитель не суммирует подзадачу.

- Chromium (Google Chrome for Testing 153.0.8010.12): **8 из 8**,
  `crm-work/slice019/browser/chromium-20261130-211447/`.
- Firefox 155.0: **8 из 8**, `crm-work/slice019/browser/firefox-20261130-211757/`.
- Edge 158.0.4370.33: **8 из 8**, `crm-work/slice019/browser/edge-20261130-212139/`.
- Яндекс Браузер 26.10.0.1890: **8 из 8**,
  `crm-work/slice019/browser/yandex-20261130-212441/`.

Итого 32 из 32 на четырёх браузерах; у каждого прогона сохранены
`main-pytest.txt`, `main.xml` и артефакты.

## Решение владельца

Срез 019 принят владельцем 2026-11-30; `main` отправлен в remote владельцем.
Финальный контрольный прогон на итоговом HEAD (`full4.log`):
**5415 прошли, 0 упали, 3 сняты со сбора** за 1:04:45.

## Ограничения

1. Первый полный прогон (`full.log`) был смешанным: код менялся во время
   него; итог 5395/12 недействителен. Второй (`full2.log`) остановлен по той
   же причине. Финальный — `full3.log` (5414 / 0).
2. В ходе браузерной отладки найден и исправлен дефект HTTP-слоя: токен формы
   сравнивался строкой с `UUID`, из-за чего стоп и переключение давали 409.
   Добавлен серверный тест обычного POST без HTMX.
3. Playwright выполняется на стенде после `e2e_reset_stand`; синтетические
   данные 016–018 удалены по решению владельца 2026-11-30.
4. Точный переход через полночь 23:58→00:07 с расчётом 9 минут доказан
   серверным тестом с управляемыми часами
   (`test_switch_closes_with_actual_minutes`, 20:58→21:07 UTC = 23:58→00:07 МСК).
   В браузере часы стенда не подменяются: E2E проверяет отображение записи
   23:58→00:07 и отдельно реальную остановку 9-минутного таймера через UI
   с точной датой старта. Это ограничение браузерного доказательства,
   а не непроверенное поведение сервиса.
5. Ревью этапа 4: круги 1–2 — возврат; круг 3 — R3 закрыт, R6/R7 закрыты
   частично (полночь и teardown как выше), полный прогон относится
   к предыдущему HEAD. Финальный прогон на итоговом HEAD — `full4.log`.
