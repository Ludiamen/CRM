---
id: TASKS-019
вид: задачи
статус: черновик
версия: 1
зависит_от: PLAN-019
основан_на: PLAN-019 sha256:b965cb63e643280c0c4c82587db361dbe1a5e6d57f5a344ab9e8be925fdad097
---

# Задачи среза 019: учёт времени и плановые трудозатраты

Этапы последовательны, общий файл — один автор. Каждый этап: RED →
реализация → GREEN → независимое ревью → коммит. Целевые прогоны БД —
под общей блокировкой `../crm-work/slice005/stage2/test.lock`, долгие —
через `systemd-run --user` с логом, статусом и кодом выхода. Сброс стенда —
только по решению владельца. В отчётах синтетические данные, секреты `***`.

Команда из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <пути относительно backend/> -q`.

## Этап 1. Хранение

- [ ] T-19001 [code] Добавить `Task.planned_minutes`, `Task.tracking_enabled`, `TimeEntry`, `TimerSlot`, `TimeClosureRequest` и миграцию после `0005` с проверками форм строк, `token`/`minutes` NOT NULL по источнику, планом 0…60000 и частичным индексом `tasks_time_active_user_uniq`. `tests/test_task_time_models.py`: `test_partial_unique_one_active_timer`, `test_row_shape_by_source`, `test_note_and_plan_bounds`, `test_timer_over_1440_minutes_allowed` — (FR-960 / FR-961 / FR-964 / NFR-763).
- [ ] T-19002 [code] Очистка записей и заявок вместе с задачей в `services/retention.py` и `stand.py` до удаления задачи; тест `test_task_purge_and_stand_remove_entries` — (FR-963).
- [ ] T-19003 [arch] Ворота: модели, retention, stand, сухая проверка миграций; имя и условие индекса проверяются в тесте миграции; ревью и коммит — (FR-960 / FR-961 / FR-963 / FR-964 / NFR-763).

## Этап 2. Сервис таймера и записей

- [ ] T-19004 [code] `services/time_entries.py`: слот и версия, `start_timer`/`stop_timer`/`switch_timer` с `expected_version`/`expected_token`, no-op повторов, 409 на устаревшие, разделяемая рекомендательная блокировка доступа, порядок «задача → слот», свежие `tasks.use` и `visible`. `tests/test_task_time_service.py`: `test_fresh_tasks_use_checked_under_lock`, `test_start_requires_matching_token`, `test_switch_closes_with_actual_minutes`, `test_short_timer_creates_nothing`, `test_repeat_start_noop`, `test_stop_requires_token_and_is_idempotent` — (FR-960 / FR-961 / NFR-763).
- [ ] T-19005 [code] Ручные записи: `add_manual` с московской датой и 1…1440, правка и удаление с окном 0…6 дней, неизменяемой датой, только заметкой у таймерной, 404 при выключенном признаке. `test_manual_limits_and_midnight`, `test_edit_delete_window_days_7_and_8`, `test_edit_delete_hidden_entries_404` — (FR-960 / FR-962 / FR-965).
- [ ] T-19006 [code] Закрытие по жизненному циклу: «Готово» и удаление — все таймеры задачи; исключение участника и смена исполнителя — потерявшие доступ; выключение признака — все таймеры задачи; проверка через карточку, доску и автоматизацию. `test_done_delete_and_member_removal_close_timers`, `test_toggle_off_stops_task_timers_only` — (FR-961 / FR-965 / NFR-763).
- [ ] T-19007 [code] Отзыв доступа: `record_revocation` под исключительной рекомендательной блокировкой, проверка фактической видимости, заявки с `timer_id`/`token`/`revoked_at`, массовый путь по всем слотам; ограничение стопа и переключения `min(now, revoked_at)`; задание `tasks_time_closures` с регистрацией в `config/cron.py`. `test_revocation_records_only_actual_loss`, `test_revocation_serializes_with_start_and_stop`, `test_mass_revocation_covers_users_without_slot`, `test_stop_after_revocation_clamps_to_revoked_at`, `test_closure_job_closes_only_matching_token_and_is_idempotent`, `test_closure_job_restored_access_does_not_skip` — (FR-961 / FR-963 / NFR-763).
- [ ] T-19008 [code] `set_plan` и `set_tracking`, аудит старта, стопа, ручной записи, правки (минуты было/стало), удаления, плана и признака; заметка вне журнала, ленты, шины, диагностики и CSV. `test_audit_shape_no_note`, `test_plan_and_toggle_audit` — (FR-964 / FR-967 / FR-968).
- [ ] T-19009 [arch] Ворота: сервисные тесты и регрессии статуса, состава, удаления, хранения; ревью и коммит — (FR-960…FR-968 / NFR-763).

## Этап 3. Конкуренция и агрегаты

- [ ] T-19010 [code] `tests/test_task_time_races.py` на отдельных соединениях PostgreSQL: одновременные старты, поздние старт/стоп/подтверждение, откат переключения, массовый отзыв против первого старта, закрытие в обеих очередностях, чужие задачи не меняются; проверять минуты, число записей и событий. — (NFR-763).
- [ ] T-19011 [code] `summary` и список: один запрос подзапросом по записям, `COALESCE`, пакетная подсветка превышения, скрытые записи и идущий интервал исключены, записи потерявших доступ учитываются. `tests/test_task_time_aggregate.py`: `test_summary_math_and_zero_plan`, `test_list_overrun_no_n_plus_one`, `test_running_interval_excluded`, `test_hidden_entries_excluded`, `test_entries_of_lost_access_authors_still_counted` — (FR-964 / FR-966 / FR-967).
- [ ] T-19012 [arch] Ворота: гонки, агрегаты, регрессия списка и карточки; ревью и коммит — (FR-964…FR-967 / NFR-763).

## Этап 4. Интерфейс и приёмка

- [ ] T-19013 [code] `urls.py`, `views/time_entries.py`, `templates/tasks/_time.html`: таймер с токеном и версией, подтверждение переключения до смены, ручная форма, правка и удаление, итог, остаток, форма плана и переключатель, подсветка в карточке и списке; 404 скрытой записи, экранирование заметки. `tests/test_task_time_views.py`: `test_foreign_and_hidden_entry_404`, `test_stale_token_and_version_conflict_409`, `test_edit_and_delete_forms_window`, `test_plan_toggle_only_editors`, `test_list_overrun_marker`, `test_note_escaped`, `test_audit_and_csv_show_metadata_only` — (FR-960…FR-968).
- [ ] T-19014 [code] Playwright `tests/e2e/test_t19_task_time.py`: переключение с предупреждением, ручная запись, правка и границы плана, скрытие факта при выключении и возврат, таймер другой задачи продолжает идти — (FR-960…FR-966).
- [ ] T-19015 [arch] Ворота: целевые модули, полный прогон, браузеры, SDD и тесты инструментов; отчёт приёмки, ревью и коммит — (FR-960…FR-968 / NFR-763).
