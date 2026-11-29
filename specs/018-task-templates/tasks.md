---
id: TASKS-018
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-018
основан_на: PLAN-018 sha256:08f223b7909540ce3729a429450f8d6f690ddceaf7f5511c80b3f30e68899966
подпись: Максим | 2026-11-29T22:38+03:00 | sha256:15072bc3693944251bf41bdf30529ec8815c2ababda0fedacebcf02718fefdd5
---

# Задачи среза 018: шаблоны и повторяющиеся задачи

Этапы последовательны. Каждый этап: тесты RED, реализация, GREEN,
независимое ревью моделью другого семейства, устранение замечаний и коммит.
Подписанные тексты не менять; отмечать выполненные задачи после проверки.
В отчётах — синтетические данные, секреты только `***`.

Команда из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <пути относительно backend/> -q`.
Прогоны на общей БД под блокировкой `../crm-work/slice005/stage2/test.lock`.
Долгие прогоны — через `systemd-run --user` с логом, статусом и кодом выхода.
Сброс стенда — только по решению владельца.

## Этап 1. Хранение и личные шаблоны

- [x] T-18001 [code] Добавить модели `TaskTemplate`, `TaskTemplateMember`, миграцию после `0003_task_depth`, правила очистки и покрытие сброса `tests/test_tasks_stand.py`. В `tests/test_task_templates.py::test_template_model_constraints` проверить уникальность участника, очистку категории и сохранение старых задач — (FR-953 / FR-954).
- [x] T-18002 [code] Реализовать `services/templates.py` по PLAN-018: доступ владельца с `tasks.use`, сохранение из видимой карточки под блокировкой, независимый снимок списков без отметок и прежнего срока, мягкое удаление. Добавить аудит изменений без пользовательского текста. `tests/test_task_templates.py`: `test_only_owner_with_tasks_use`, `test_save_from_hidden_card_is_not_found`, `test_snapshot_drops_state_deadline_and_links`, `test_template_audit_excludes_user_text` — (FR-953 / FR-954 / FR-959).
- [x] T-18003 [code] Реализовать ручное создание из шаблона с разрешёнными одноразовыми поправками через `services/tasks.py` и `services/checklists.py`: обычная проверка назначения и срока, копии пунктов, одна транзакция. `tests/test_task_templates.py`: `test_manual_create_uses_task_rules`, `test_instances_have_independent_checklists`, `test_copy_failure_rolls_back` — (FR-954 / FR-955).
- [x] T-18004 [arch] Ворота: `tests/test_task_templates.py tests/test_tasks_stand.py tests/test_tasks_create.py tests/test_tasks_checklists.py tests/test_tasks_audit.py`; сухая проверка миграций `tasks`, независимое ревью и коммит — (FR-953 / FR-954 / FR-955 / FR-959).

## Этап 2. Расчёт моментов расписания

- [ ] T-18005 [code] Реализовать в `services/template_recurrence.py` валидацию и чистые `latest_due(rule, *, after, now)` / `next_due(rule, *, after)`. Проверить арифметику дня/недели, месяцы без нужного числа, конец по включительной дате, московскую дату, исключительный курсор, невозможные правила и длительные простои. `tests/test_task_template_recurrence.py`: `test_first_day_and_monday_anchor`, `test_month_missing_day_and_leap_year`, `test_inclusive_end_and_exclusive_cursor`, `test_moscow_date_roundtrip`, `test_long_gap_returns_only_latest`, `test_impossible_monthly_rule_is_bounded` — (FR-956 / FR-957 / NFR-762).
- [ ] T-18006 [arch] Ворота: `tests/test_task_template_recurrence.py`; сверка ограниченности вычислений, независимое ревью и коммит — (FR-956 / FR-957 / NFR-762).

## Этап 3. Расписания и фоновые запуски

- [ ] T-18007 [code] Добавить `TaskTemplateSchedule`, `TaskTemplateRun` и миграцию. Уникальность расписания на шаблон и запуска на `(schedule, scheduled_at)`, индекс кандидатов, `SET_NULL` для ссылки результата. В `services/template_runs.py` реализовать `save_schedule`, `pause_schedule`, `resume_schedule` с правом владельца и блокировкой «шаблон → расписание», включением только будущих моментов и сохранением истории. `tests/test_task_template_runs.py`: `test_schedule_constraints`, `test_edit_and_resume_do_not_backfill`, `test_delete_retains_run_result` — (FR-953 / FR-956 / FR-959 / NFR-761).
- [ ] T-18008 [code] Реализовать `run_due` и регистрацию в `config/cron.py`: одно транзакционное создание за последний момент, обычное назначение и внутренний допуск прошедшего срока. Сохранить действующий `on_commit` шины; успех, копии и аудит атомарны. Проверять права заново, постоянный отказ приостанавливает, временный — повтор после `retry_not_before`. `tests/test_task_template_runs.py`: `test_catchup_from_planned_date`, `test_permission_loss_pauses_without_task`, `test_temporary_failure_retries_without_partial_task`, `test_end_date_and_success_limit`, `test_past_deadline_only_for_scheduled_creation`, `test_batch_limit_and_fair_retry` — (FR-956 / FR-957 / FR-958 / FR-959 / NFR-761 / NFR-762).
- [ ] T-18009 [code] В том же модуле добавить `test_two_workers_one_task` и `test_stop_and_delete_serialize_with_run`: отдельные соединения PostgreSQL, обе очередности при остановке и удалении, точечная очистка тестовых строк владельцем схемы. Проверить, что воркер действительно ждёт блокировку либо пропускает занятую запись согласно реализации — (FR-953 / FR-958 / NFR-761).
- [ ] T-18010 [arch] Ворота: `tests/test_task_template_runs.py tests/test_task_template_recurrence.py tests/test_task_templates.py tests/test_tasks_audit.py tests/test_calendar_meeting_tasks.py tests/test_sd_012_tasks.py`; сухая проверка миграций, независимое ревью и коммит — (FR-953 / FR-956 / FR-957 / FR-958 / FR-959 / NFR-761 / NFR-762).

## Этап 4. Интерфейс и приёмка

- [ ] T-18011 [code] Подключить список, конфигурацию расписания, остановку/возобновление, историю и входы из карточки и раздела задач: `apps/tasks/urls.py`, `views/templates.py`, `backend/templates/tasks/templates/`. Использовать обычную форму создания и виджет даты; изменения только POST/CSRF. `tests/test_task_template_views.py`: `test_foreign_template_and_history_are_404`, `test_result_link_uses_task_visibility`, `test_edit_and_create_preserve_validation` — (FR-953 / FR-954 / FR-955 / FR-956 / FR-958 / FR-959).
- [ ] T-18012 [code] Написать `backend/tests/e2e/test_t18_task_templates.py`: `test_snapshot_and_independent_copies`, `test_schedule_and_latest_catchup`, `test_pause_on_denial_and_delete_keeps_task`; использовать управляемое время планового тика на стенде и данные приёмки SPEC-018 — (FR-953 / FR-954 / FR-955 / FR-956 / FR-957 / FR-958 / FR-959 / NFR-761).
- [ ] T-18013 [arch] Ворота: `tests/test_task_template_views.py`, полный серверный прогон, проверка миграций, Playwright по трём сценариям и измерение ограниченности тика на длинном простое. Зафиксировать версии браузеров, логи, команды и результаты. Выполнить SDD и тесты инструментов, независимое ревью, коммит и передать отчёт приёмки владельцу — (FR-953 / FR-954 / FR-955 / FR-956 / FR-957 / FR-958 / FR-959 / NFR-761 / NFR-762).
