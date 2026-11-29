---
id: REV-TASKS-018
вид: отчёт
статус: черновик
версия: 1
проверяет: TASKS-018 sha256:15072bc3693944251bf41bdf30529ec8815c2ababda0fedacebcf02718fefdd5
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки TASKS-018

Вердикт: **годен к подписи** с одной редакционной находкой (М1).

Задачи `specs/018-task-templates/tasks.md` корректно раскладывают подписанный PLAN-018
(и SPEC-018) на 13 задач в четырёх последовательных этапах. Трассировка FR→задачи→тесты полная,
команда pytest совпадает с `deploy/run-tests.sh` и конвенцией TASKS-017, конкуренция PostgreSQL
и приёмка SPEC-018 покрыты. Блокирующих и важных находок нет.

## Основание и согласованность с PLAN-018

- `основан_на: PLAN-018 sha256:08f223b7909540ce3729a429450f8d6f690ddceaf7f5511c80b3f30e68899966`
  совпадает с подписанным PLAN-018 (подпись 2026-11-29, тот же отпечаток). `зависит_от: PLAN-018` —
  по конвенции TASKS-017 (`зависит_от: PLAN-017`).
- Этапность повторяет PLAN-018: «тесты RED → реализация → GREEN → независимое ревью → коммит»;
  каждый этап заканчивается задачей `[arch]` (ворота + независимое ревью + коммит).
- Все имена тестов из RED→GREEN-списков PLAN-018 присутствуют; дополнительно добавлены тесты
  ограничений модели/расписания и аудита (`test_template_model_constraints`, `test_schedule_constraints`,
  `test_edit_and_resume_do_not_backfill`, `test_delete_retains_run_result`, `test_template_audit_excludes_user_text`) —
  это закономерная детализация «обновить тесты аудита и сброса стенда» и проверки ограничений из PLAN-018.

## Трассировка FR → задачи → тесты

| Требование | Задачи | Тесты (названы) |
|---|---|---|
| FR-953 | T-18001/02/07/09/11/12 | `test_only_owner_with_tasks_use`, `test_foreign_template_and_history_are_404`, `test_delete_retains_run_result`, `test_stop_and_delete_serialize_with_run`, `test_snapshot_and_independent_copies` |
| FR-954 | T-18001/02/03/11/12 | `test_template_model_constraints`, `test_snapshot_drops_state_deadline_and_links`, `test_instances_have_independent_checklists` |
| FR-955 | T-18003/11/12 | `test_manual_create_uses_task_rules`, `test_copy_failure_rolls_back`, `test_edit_and_create_preserve_validation` |
| FR-956 | T-18005/07/08/11/12 | `test_first_day_and_monday_anchor`, `test_inclusive_end_and_exclusive_cursor`, `test_end_date_and_success_limit`, `test_schedule_and_latest_catchup` |
| FR-957 | T-18005/08/12 | `test_month_missing_day_and_leap_year`, `test_long_gap_returns_only_latest`, `test_catchup_from_planned_date`, `test_past_deadline_only_for_scheduled_creation` |
| FR-958 | T-18008/09/11/12 | `test_permission_loss_pauses_without_task`, `test_temporary_failure_retries_without_partial_task`, `test_pause_on_denial_and_delete_keeps_task` |
| FR-959 | T-18002/07/08/11/12 | `test_template_audit_excludes_user_text`, `test_edit_and_resume_do_not_backfill`, `test_result_link_uses_task_visibility` |
| NFR-761 | T-18007/08/09/12 | `test_schedule_constraints`, `test_two_workers_one_task`, `test_stop_and_delete_serialize_with_run` |
| NFR-762 | T-18005/08/13 | `test_impossible_monthly_rule_is_bounded`, `test_batch_limit_and_fair_retry`, измерение ограниченности тика в T-18013 |

Все девять требований SPEC-018 (FR-953…959, NFR-761…762) покрыты; пропусков нет. Нумерация
T-18001…18013 последовательна, коллизий с другими срезами нет.

## Команда pytest (deploy/run-tests.sh)

- `deploy/run-tests.sh` делает `cd /app/backend` и `exec /opt/venv/bin/python -m pytest "$@"`; сервис
  `test` в `deploy/docker-compose.yml` имеет `profiles: ["test"]` и `entrypoint: ["sh", "/run-tests.sh"]`.
- Команда в задачах `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <пути относительно backend/> -q`
  дословно совпадает с подписанным TASKS-017 (строка 22) и корректно передаёт пути и `-q` в pytest.
- Регрессионные файлы ворот существуют: `tests/test_tasks_create.py`, `test_tasks_checklists.py`,
  `test_tasks_audit.py`, `test_tasks_stand.py`, `test_calendar_meeting_tasks.py`, `test_sd_012_tasks.py`.

## Конкуренция PostgreSQL и приёмка

- T-18009 прямо требует «отдельные соединения PostgreSQL, обе очередности при остановке и удалении,
  точечная очистка тестовых строк владельцем схемы» и проверить, что воркер действительно ждёт блокировку
  либо пропускает занятую запись — соответствует PLAN-018 («реальные отдельные соединения PostgreSQL,
  как в тестах среза 017») и NFR-761.
- T-18012 называет три e2e-теста, сопоставленные трём пунктам приёмки SPEC-018:
  `test_snapshot_and_independent_copies` (приёмка 1), `test_schedule_and_latest_catchup` (приёмка 2),
  `test_pause_on_denial_and_delete_keeps_task` (приёмка 3). T-18013 доводит Playwright по трём сценариям
  и измерение ограниченности тика на длинном простое (NFR-762, «не растёт с числом пропущенных дат»).

## Находки

### М1. Устаревший путь блокировки общей БД
Строка «Прогоны на общей БД под блокировкой `../crm-work/slice005/stage2/test.lock`» указывает на
несуществующий путь: в `crm-work/` есть только slice007–slice017 (slice005 нет), `.lock`-файлов в
`crm-work/` нет, а префикс `../` уводит за пределы репозитория (`/home/gpgr/Документы/crm-work/`).
Подписанный TASKS-017 использует общую формулировку «под общей блокировкой» без фиксированного пути.
Рекомендуется привести путь к текущей конвенции (например `crm-work/slice018/…`) либо убрать
конкретный путь. На трассировку и подпись не влияет, но исполнителя может запутать.

## Ворота и механическая проверка

- Отпечаток получен командой `python3 tools/sdd.py отпечаток specs/018-task-templates/tasks.md`:
  `sha256:15072bc3693944251bf41bdf30529ec8815c2ababda0fedacebcf02718fefdd5` — значение во frontmatter.
- `python3 tools/sdd.py проверить`: 212 документов, 0 ошибок, 0 предупреждений.
- `python3 -m unittest discover -s tools -p "test_*.py"`: 176 тестов, OK.
- Маркеров `[НУЖНО УТОЧНИТЬ]` и секретов нет; слово `bitrix` в тексте отсутствует.
- Коммитов и пуша нет.

## Что осталось за пределами проверки

Исполнение (модели, миграции, сервисы, вьюхи, тесты) не реализовано и не запускалось; проверены только
задачи и их соответствие подписанным PLAN-018/SPEC-018, SDD, команде pytest и текущему коду. Браузерный
проход и нагрузка не выполнялись.
