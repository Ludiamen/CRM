---
id: TASKS-019
вид: задачи
статус: утверждён
версия: 5
зависит_от: PLAN-019
основан_на: PLAN-019 sha256:b965cb63e643280c0c4c82587db361dbe1a5e6d57f5a344ab9e8be925fdad097
подпись: Максим | 2026-11-30T10:20+03:00 | sha256:5800c495530c0a7773bae9f6ab79ee0cfd608c8896819bd7d07ce3a26a8c0f62
---

# Задачи среза 019: учёт времени и плановые трудозатраты

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общей блокировкой `../crm-work/slice005/stage2/test.lock`;
долгие — через `systemd-run --user` со статусом, логом и кодом выхода.
Сброс стенда — только по решению владельца. Данные синтетические, секреты `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <файлы относительно backend/> -q`.
RED фиксируется как падение именно ожидаемого поведения (нет модуля, нет поля,
неверный исход), а не синтаксическая ошибка.

## Этап 1. Хранение

- [x] T-19001 [code] Модели и миграция после `0005_task_template_schedules.py`: `Task.planned_minutes` (null), `Task.tracking_enabled` (default True), `TimeEntry` (`work_date NOT NULL`, `source`, `minutes`, `note≤500`, `started_at`, `ended_at`, `token`), `TimerSlot(user OneToOne, version, active_entry SET_NULL, last_token, last_closed_at)`, `TimeClosureRequest(timer_id, token, user_id, revoked_at)`. Индексы `(task, work_date)` и `(user, ended_at)`; частичный уникальный `tasks_time_active_user_uniq` по `(user)` с предикатом `ended_at IS NULL AND source='timer'`; проверки форм строк и плана 0…60000; старым задачам план `NULL`, учёт включён. `tests/test_task_time_models.py`: `test_active_timer_index_name_and_predicate` (имя и SQL-предикат из миграции), `test_partial_unique_one_active_timer`, `test_row_shape_by_source`, `test_note_and_plan_bounds`, `test_timer_over_1440_minutes_allowed`, `test_existing_tasks_get_plan_null_and_tracking_on` — (FR-960 / FR-961 / FR-964 / NFR-763).
- [x] T-19002 [code] Очистка в `backend/apps/tasks/services/retention.py` и `backend/apps/tasks/stand.py` до удаления задачи. Обычная уборка задачи удаляет её записи и заявки, но **не** удаляет и не обнуляет `TimerSlot` сотрудника; слот трогает только полный сброс стенда. `tests/test_task_time_models.py::test_task_purge_and_stand_remove_entries` (записи и заявки задачи исчезают, слот сотрудника сохраняется), `test_full_stand_reset_clears_slots` — (FR-963).
- [x] T-19003 [arch] Ворота: `tests/test_task_time_models.py tests/test_tasks_retention.py tests/test_tasks_stand.py`; `manage.py makemigrations tasks --check --dry-run`; ревью и коммит — (FR-960 / FR-961 / FR-963 / FR-964 / NFR-763).

## Этап 2. Сервис таймера, записей и отзыва

- [ ] T-19004 [code] `services/time_entries.py`: `TimerSlot` и версия, `start_timer(actor, task_id, *, expected_version, expected_token)`, `stop_timer(actor, *, token, version)`, `switch_timer(actor, *, from_token, expected_version, task_id)`. Разделяемая рекомендательная блокировка `tasks:time:access` → задачи по PK → слоты по PK; при смене набора — прерывание транзакции, новая транзакция, не более трёх раз, затем 409 без изменений. После блокировок — свежие `permissions.permissions_of(actor, fresh=True)` и `access.visible`; порядок проверок стопа: пустой слот и `last_token` — no-op, иначе версия и токен активной записи. `tests/test_task_time_service.py`: `test_fresh_tasks_use_checked_under_lock`, `test_start_requires_matching_token`, `test_stale_start_after_stop_conflicts_by_version`, `test_switch_closes_with_actual_minutes` (23:58→00:07 = 9, дата старта), `test_short_timer_creates_nothing`, `test_short_timer_stop_repeat_is_noop`, `test_repeat_start_noop`, `test_stop_requires_token_and_is_idempotent`, `test_stale_stop_with_new_timer_conflicts` — (FR-960 / FR-961 / NFR-763).
- [ ] T-19005 [code] Ручные записи: `add_manual` (московская дата, сегодня разрешено, будущее отклонено, 1…1440), `update_entry`/`delete_entry` (окно 0…6 дней, неизменяемая дата, своя запись, свежие права и видимость под блокировкой, таймерная — только заметка, удаление таймерной запрещено, 404 при выключенном признаке). `tests/test_task_time_service.py`: `test_manual_limits_and_midnight`, `test_edit_delete_window_days_7_and_8`, `test_edit_delete_hidden_entries_404`, `test_foreign_entry_and_manager_cannot_edit` — (FR-960 / FR-962 / FR-965).
- [ ] T-19006 [code] Закрытие по жизненному циклу в `services/tasks.py`: `change_status` перечитывает задачу под блокировкой; на «Готово» и мягком удалении закрываются **все** таймеры задачи без проверки видимости; при явном исключении участника — его таймер даже при сохранённой видимости по другой роли; при смене исполнителя — таймеры потерявших доступ; общий путь для карточки, доски и `automation.py`. `tests/test_task_time_service.py`: `test_done_closes_all_task_timers`, `test_soft_delete_closes_all_task_timers`, `test_member_removal_closes_even_if_still_visible`, `test_assignee_change_closes_lost_access`, `test_board_and_automation_paths_close_timers` — (FR-961 / NFR-763).
- [ ] T-19007 [code] Отзыв доступа: `record_revocation(user_ids, revoked_at)` вызывается до коммита из `membership.add_members/transfer_member/remove_member/set_marks`, `structure.move_unit/delete_unit`, `forget_users`/`forget_all`, смены исполнителя и состава задачи. Исключительная рекомендательная блокировка `tasks:time:access` берётся **до** любых строк внешней операции доступа; если после захвата набор затронутых строк изменился, повторяется вся транзакция изменения доступа, а не только отзыв (до трёх раз, затем 409). Далее задачи по PK, слоты всех затронутых по PK (отсутствующие создаются), повторное чтение фактической видимости; заявки на конкретный `timer_id` и токен; массовый путь перечисляет сотрудников без слота и проверяет `tasks.use`. Стоп и переключение при заявке ограничены `min(now, revoked_at)`. Задание `tasks_time_closures` (`maintenance`, `*/5`, до 50 заявок, отдельная транзакция на заявку, закрытие только совпавшего токена, удаление отработанной/устаревшей заявки). `tests/test_task_time_service.py`: `test_revocation_records_only_actual_loss`, `test_revocation_serializes_with_start_and_stop`, `test_mass_revocation_covers_users_without_slot`, `test_stop_after_revocation_clamps_to_revoked_at`, `test_closure_job_closes_only_matching_token_and_is_idempotent`, `test_closure_job_restored_access_does_not_skip`, `test_revocation_survives_subscriber_failure` — (FR-961 / FR-963 / NFR-763).
- [ ] T-19008 [code] `set_plan` и `set_tracking` (свежие `tasks.use` и `can_edit_fields`, 0…60000; выключение — все таймеры задачи, скрытие и аудит в одной транзакции), аудит старта, стопа, ручной записи, правки (минуты было/стало обязательно), удаления, плана и признака; заметка вне журнала, CSV, ленты, шины и диагностики; событие правки заметки — только факт. `tests/test_task_time_service.py`: `test_plan_and_toggle_audit`, `test_audit_shape_no_note`, `test_toggle_off_closes_and_hides_in_one_transaction` — (FR-964 / FR-967 / FR-968).
- [ ] T-19009 [arch] Ворота: `tests/test_task_time_service.py tests/test_tasks_edit.py tests/test_tasks_audit.py tests/test_tasks_retention.py tests/test_org_membership.py tests/test_tasks_access.py`; ревью и коммит — (FR-960…FR-968 / NFR-763).

## Этап 3. Конкуренция и агрегаты

- [ ] T-19010 [code] `tests/test_task_time_races.py` на отдельных соединениях PostgreSQL по образцу `test_task_template_races.py` (управляемый порядок ожидания, `lock_timeout`, точечная уборка через `migrate`). Матрица с исходом по каждому сценарию:
  `test_two_starts_same_user_one_timer_one_conflict` — один активный таймер, один 409;
  `test_starts_on_two_tasks_do_not_create_two_timers` — один таймер;
  `test_switch_rollback_keeps_previous_timer_and_no_events` — прежний активен, ноль новых записей и событий;
  `test_stale_start_and_stop_after_switch_change_nothing` и `test_stale_confirmation_after_switch_changes_nothing` — 409, без записей;
  `test_stop_vs_start_no_double_close` — одна закрытая запись, один факт;
  `test_done_vs_start_both_orders` — старт до «Готово» закрыт на моменте завершения (одно событие), старт после «Готово» разрешён и остаётся активным: завершение не запрещает новое время;
  `test_delete_vs_start_both_orders` — **ноль** активных таймеров; если старт успел первым — закрытая запись и одно событие стопа, если первым было удаление — ни записи времени, ни события старта или стопа;
  `test_member_removal_vs_start_both_orders` — закрыт только таймер исключённого участника, таймеры других сотрудников на этой задаче остаются;
  `test_toggle_off_vs_start_both_orders` — ноль активных таймеров **у всей задачи**, чужие задачи не тронуты;
  `test_delete_vs_manual_entry_both_orders` — запись либо сохранена скрытой, либо отклонена, без частичной;
  `test_manual_entry_vs_toggle_off_both_orders` — ввод до выключения сохранён скрытым, после — отклонён;
  `test_manual_entry_vs_mass_revocation` — ввод после отзыва отклонён, до отзыва сохранён;
  `test_mass_revocation_vs_first_start` — старт после отзыва отклонён, до отзыва закрыт на `revoked_at`;
  `test_audit_failure_rolls_back_single_mutation` и `test_audit_failure_rolls_back_plan_and_toggle` — ноль изменений, ноль событий.
  В каждом — число записей, событий, активных таймеров и сохранённые минуты. Меняются только таймеры в области операции: при выключении, «Готово» и удалении — все таймеры этой задачи, при исключении — таймер исключённого, при переключении — слот сотрудника; таймеры других задач и сотрудников вне области не изменены — (NFR-763).
- [ ] T-19011 [code] `summary` и список: сумма подзапросом по записям, `COALESCE`, пакетная подсветка; `NULL`/0 без остатка и подсветки; идущий интервал исключён; выключение скрывает данные учёта (план, факт, остаток, подсветку), но не саму задачу и не её другие поля; удалённая задача скрыта целиком; вклад автора, потерявшего доступ, остаётся в сумме для остальных; родитель не суммирует подзадачи; сумма при нескольких строках состава не удваивается. `tests/test_task_time_aggregate.py`: `test_summary_math_and_zero_plan`, `test_list_overrun_no_n_plus_one`, `test_running_interval_excluded`, `test_hidden_entries_excluded`, `test_entries_of_lost_access_authors_still_counted`, `test_sum_with_several_members_not_doubled`, `test_parent_excludes_subtasks` — (FR-964 / FR-966 / FR-967).
- [ ] T-19012 [arch] Ворота: `tests/test_task_time_races.py tests/test_task_time_aggregate.py tests/test_tasks_list.py tests/test_tasks_card_section.py`; ревью и коммит — (FR-964…FR-967 / NFR-763).

## Этап 4. Интерфейс и приёмка

- [ ] T-19013 [code] `backend/apps/tasks/urls.py`, `views/time_entries.py`, `backend/templates/tasks/_time.html`: таймер с токеном и версией, подтверждение переключения до смены, ручная форма, правка и удаление, итог, остаток, план и переключатель, подсветка в карточке и списке; 404 скрытой записи; заметка экранирована и не ищется; все мутации POST с CSRF, отказ без изменений. `tests/test_task_time_views.py`: `test_foreign_and_hidden_entry_404`, `test_stale_token_and_version_conflict_409`, `test_edit_and_delete_forms_window`, `test_plan_toggle_only_editors`, `test_list_overrun_marker`, `test_note_escaped`, `test_note_absent_from_audit_feed_bus_and_csv`, `test_audit_view_without_task_access_shows_metadata_only`, `test_without_audit_view_no_journal_or_csv`, `test_post_csrf_and_refusal_changes_nothing` — (FR-960…FR-968).
- [ ] T-19014 [code] Playwright `backend/tests/e2e/test_t19_task_time.py`: `test_two_employees_independent_timers`, `test_switch_with_confirmation_and_stale_tab_refused`, `test_midnight_minutes_and_short_stop`, `test_manual_edit_delete_window_and_note_only`, `test_access_loss_and_deleted_task_hide_entries`, `test_plan_bounds_and_overrun_without_side_effects`, `test_toggle_hides_fact_stops_task_timers_and_restores`, `test_parent_does_not_sum_subtasks` — сценарии соответствуют четырём пунктам приёмки SPEC-019 — (FR-960…FR-967).
- [ ] T-19015 [arch] Ворота: целевые модули, полный серверный прогон, проверка миграций, Playwright на стенде, SDD и тесты инструментов; в отчёте — таблица `FR → T → тест → пункт приёмки`, версии браузеров, логи и ограничения; ревью и коммит — (FR-960…FR-968 / NFR-763).
