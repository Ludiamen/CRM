---
id: REV-CODE-022-STAGE3
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-022-STAGE3; HEAD ecd3e0dd89889f03444a9119f54a783513d1ebf5; файлы backend/apps/tasks/services/templates.py, backend/apps/tasks/services/template_runs.py, backend/apps/tasks/views/template_pages.py, backend/templates/tasks/templates/edit.html, backend/tests/test_task_flow_templates.py, backend/tests/test_task_flow_template_races.py
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-12-02
---

# Независимое ревью этапа 3 среза 022 (T-22010…T-22012)

## Вердикт

**Этап годен.** Блокирующих и важных замечаний нет; две находки низкой
важности (R22-1…R22-2). Проверены незакоммиченные изменения рабочего дерева
поверх HEAD `ecd3e0d`, а не только сами файлы: необязательная группа шаблона,
передача группы при ручном создании и расписании, приоритет потока над
исполнителем шаблона, savepoint всего экземпляра и откат, порядок блокировок
«группа → поток → задача», форма выбора группы и гонки сверены с подписанными
SPEC-022 (FR-1006, FR-1007, NFR-778), PLAN-022, TASKS-022 (этап 3), CONST и
`docs/sdd-process.md`.

RED подтверждён как падение именно ожидаемого поведения (группа не
сохранялась и не передавалась, форма не содержала группу, запуск не учитывал
ограничения группы, `TasksError` после чек-листа оставлял задачу и курсор),
GREEN — независимый прогон **43 passed** (полная выборка четырёх файлов);
регрессия трёх файлов — **20 passed**; `makemigrations --check` чист.
В тестах нет `skip`/`xfail`.

Вердикт относится к объёму этапа 3 (шаблоны с группой). Интерфейс прав,
уведомления и приёмка — следующие этапы и здесь не проверялись.

## Что проверялось и подтверждено по первичным данным

1. **FR-1006 (сохранение/очистка группы).** `save_template` принимает `group`
   и проверяет её через `tasks._group_for(actor, …, lock=True)`: удалённая —
   `group_missing`, архивная — `group_archived`, не участник — `group_member_required`,
   пустое значение — `None` (очистка) (`templates.py:64–67`, `tasks.py:91–111`).
   `stored_fields` включает `group_id`, поэтому смена группы попадает в
   `changed` и журнал. Членство проверяется через `group_access.is_member`,
   который требует `groups.use` и активность — чужой открытой группе подмены
   нет (`test_template_saves_visible_group_only`,
   `test_template_group_archived_rejected`,
   `test_template_form_rejects_foreign_group`).

2. **FR-1007 (передача группы, приоритет потока).** `create_task_from_template`
   добавляет `fields["group"] = template.group_id` (`templates.py:143`);
   `template_runs._create` передаёт `group=template.group_id` в `tasks.create`
   (`template_runs.py:134`). При включённом потоке `tasks.create` заменяет
   исполнителя потоком и исключает его из `members`/`observers` без
   `member_is_assignee` (`tasks.py:140–146`). Проверка уволенного сохранённого
   исполнителя шаблона выполняется в `_run_one` только при `not flow_enabled`
   (`template_runs.py:190–191`): при включённом потоке не мешает, при
   выключенном — прежняя пауза `assignee_dismissed`
   (`test_dismissed_template_assignee_does_not_block_flow`,
   `test_flow_off_dismissed_assignee_pauses`).

3. **FR-1005/FR-1007 (срок).** Явный срок шаблона (`rule.deadline_days`) в
   `_create` считается от плановой даты `due` и передаётся непустым в
   `flow.apply`, который его не пересчитывает (`template_runs.py:127–129`,
   `tasks/services/flow.py:24`). Без явного срока `deadline=None`, и поток
   ставит `add_working_days(moscow_today(), workdays)` от фактической даты
   (`test_template_explicit_deadline_wins`,
   `test_overdue_run_without_explicit_deadline_uses_creation_date`).

4. **NFR-778 / savepoint и откат.** Весь экземпляр — `_create` (задача,
   копирование чек-листов, `TaskTemplateRun(result="created")`), продвижение
   указателя расписания и `audit.record` — в одном вложенном
   `with transaction.atomic()` (`template_runs.py:182–202`). При `TasksError`
   savepoint откатывается, затем внешняя транзакция пишет паузу и запись
   `denied` через `_deny` (`template_runs.py:203–207`); `schedule.refresh_from_db()`
   восстанавливает Python-экземпляр расписания после отката. Уведомление —
   `transaction.on_commit` только на пути успеха (`template_runs.py:208–210`),
   поэтому при откате `notify` не вызывается, частичных эффектов нет.
   `test_checklist_failure_rolls_back_task_and_cursor` проверяет все четыре
   исхода: нет задачи, нет курсора (`last_assignee_id is None`), нет
   успешной записи запуска, нет чек-листов и нет уведомления. Повторного
   выбора исполнителя нет: `flow.apply`/`assign_for_task` вызывается один раз,
   а исключение очередника — внутри `tasks.create` (`tasks.py:145–146`).

5. **Порядок блокировок.** Разделяемый advisory-ключ групп берётся до строк:
   `_run_one` — `templates.access.lock_groups_read()` в начале внешней
   транзакции (`template_runs.py:152`); `save_template`,
   `create_task_from_template`, `save_from_task` — `access.lock_groups_read()`
   до `select_for_update` строки (`templates.py:54,111,140`). Ранний
   разделяемый ключ в `save_from_task` добавлен осознанно: иначе появление
   ключа в вызываемом `save_template` нарушило бы порядок «advisory до строк
   задач». Далее строка шаблона → строка расписания → строка группы
   (`_group_for(lock=True)`) → строка потока (`assign_for_task`) → строки
   задач. Архив/состав/передача берут исключительный ключ до строки
   (`groups.py:164,177,190,207`, `members.py:50,65`); повышения shared→exclusive
   после захвата строки нет, цикл снят. Гонки
   `test_template_run_with_checklist_vs_archive`, `test_template_run_vs_member_removal`,
   `test_template_run_vs_owner_transfer` воспроизводят сериализацию на
   отдельных соединениях (ThreadPoolExecutor + `connections.close_all()`).

6. **Форма.** `_context` отдаёт только доступные неархивные группы членства
   (`visible_groups(...).filter(members__user=request.user, archived_at__isnull=True)`),
   выбранное значение и список людей/категорий; POST читает
   `data.get("group") or None` (`template_pages.py:49–52,122`). Подменённый
   POST чужой группой отклоняется в `save_template` (`group_member_required`),
   форма возвращает ошибку и не меняет шаблон. Личная доступность SPEC-018
   не тронута: `get_template` по-прежнему фильтрует `owner=actor`.
   (`test_template_form_group_get_post`, `test_template_form_rejects_foreign_group`).

7. **Регрессии 018.** Шаблон без группы идёт прежним путём: `_group_for`
   возвращает `None`, `flow_enabled=False`, срок/исполнитель — как до среза
   (`test_template_without_group_unchanged`). Регрессия
   `test_task_templates.py` + `test_task_template_runs.py` в основной выборке
   и `test_task_template_views.py` + `test_groups_races.py` + `test_tasks_models.py`
   в дополнительной — зелёные.

## Находки

### R22-1 — низкая: охранный тест двух ticks добавлен после RED

- **Факт.** `test_parallel_ticks_one_schedule_with_flow_no_duplicate` — сверх
  планового объёма (21 точное имя задания). `red.log` и `green.log` отражают
  42 собранных теста (18 шаблонов + 3 гонки + регрессия), тогда как финальная
  выборка содержит 43 — четвёртый тест гонок отсутствует в RED и GREEN
  основного артефакта. RED для него не продемонстрирован.
- **Доказательство.** `crm-work/slice022/stage3/red.log` → `19 failed, 23 passed`
  (= 42); `green.log` → `42 passed`. Независимый прогон той же выборки четырёх
  файлов → **43 passed**. Тест покрыт `gates.log` (21 passed, включая
  `test_task_flow_template_races.py::test_parallel_ticks_one_schedule_with_flow_no_duplicate`)
  и зелёный. В RED он был бы красным (до этапа 3 `_create` не передавал
  `group`, задача не попадала в поток и `task.assignee_id` не был бы `users[1]`).
- **Требуемое исправление.** Не блокирует. Достаточно отметить в отчёте
  исполнителя, что охранный тест добавлен после фиксации RED; при желании —
  перезаписать `red.log`/`green.log` финальной выборкой. Фактическое поведение
  проверено независимым прогоном.

### R22-2 — низкая: повторная проверка группы при каждом сохранении без явной группы

- **Факт.** `save_template` в ветке `elif template.group_id is not None`
   повторно вызывает `_group_for(actor, template.group_id, lock=True)`
   (`templates.py:66–67`). Поэтому редактирование шаблона, у которого группа
   успела стать архивной/удалённой или владелец потерял членство, блокируется
   с `group_archived`/`group_missing`/`group_member_required` даже тогда, когда
   редактируются только чек-листы (`template_pages.py:170` передаёт лишь
   `checklist_data`, без `group`). Группа в этом состоянии не отображается в
   списке выбора формы, но владелец может восстановить состояние через основную
   форму, выбрав «Без группы».
- **Доказательство.** `backend/apps/tasks/services/templates.py:66–67` против
   вызова `save_template(request.user, template_id=template.pk, checklist_data=groups)`
   в `backend/apps/tasks/views/template_pages.py:170`. FR-1006 предписывает
   паузу запуска, а не блокировку правки несвязанных полей; SPEC это явно не
   покрывает.
- **Требуемое исправление.** Не блокирует. Допустимо как усиленная проверка.
   Если владельцу нужно позволить править чек-листы/текст при архивной группе —
   перенести повторную проверку в путь запуска, а в `save_template` проверять
   группу только когда она передана явно или меняется.

## Проверки инструментами

- Основная выборка этапа 3 (независимый прогон под общей блокировкой):
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_flow_templates.py tests/test_task_flow_template_races.py tests/test_task_templates.py tests/test_task_template_runs.py -q'`
  → **43 passed in 54.24s**.
- Регрессия (независимый прогон под общей блокировкой):
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_template_views.py tests/test_groups_races.py tests/test_tasks_models.py -q'`
  → **20 passed in 46.28s**.
- Миграции:
  `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T --entrypoint /opt/venv/bin/python test manage.py makemigrations groups tasks --check --dry-run`
  → **No changes detected in apps 'groups', 'tasks'**.
- Артефакты исполнителя: `red.log` (`19 failed, 23 passed`), `green.log`
  (`42 passed`), `gates.log` (`21 passed`), `tools-tests.log` (`176 OK`),
  `sdd.log`/`sdd-final.log` (`263 документа, 0 ошибок, 0 предупреждений`).
- `git diff --check` чист; подписанные документы SPEC-022/PLAN-022/TASKS-022,
  CONST и `docs/sdd-process.md` не изменены; миграций нет. В новых тестах нет
  `skip`/`xfail`; точные имена тестов T-22010…T-22011 присутствуют полностью.
