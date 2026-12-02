---
id: REV-CODE-022-STAGE2
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-022-STAGE2; HEAD 3d21b40d14cbebef7566a31c3607c6ec504075e2; файлы backend/apps/groups/services/flow.py, backend/apps/org/services/calendar.py, backend/apps/tasks/services/flow.py, backend/apps/tasks/services/tasks.py, backend/apps/tasks/services/errors.py, backend/tests/test_task_flow_service.py, backend/tests/test_task_flow_races.py
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-12-02
---

# Независимое ревью этапа 2 среза 022 (T-22005…T-22009)

## Вердикт

**Этап годен.** Блокирующих и важных замечаний нет; три находки низкой
важности (R22-1…R22-3). Проверены незакоммиченные изменения рабочего
дерева поверх HEAD `3d21b40`, а не только сами файлы: очередь, системное
назначение, срок по рабочему календарю, порядок блокировок и гонки сверены
с подписанными SPEC-022, PLAN-022, TASKS-022 (этап 2), CONST и
`docs/sdd-process.md`. RED подтверждён как падение ожидаемого поведения
(отсутствие модуля `groups.services.flow` и `calendar.add_working_days`,
неверный исход назначения), GREEN — 31/31; регрессия пяти файлов — 43/43;
`makemigrations --check` чист.

Вердикт относится к объёму этапа 2 (поток, очередь, назначение, срок,
обычные гонки создания). Шаблонные пути, интерфейс и уведомления — следующие
этапы и здесь не проверялись.

## Что проверялось и подтверждено по первичным данным

1. **FR-1000…1003, FR-1013, NFR-774, NFR-776.** Очередь — действующие
   `GroupMember` без владельца (`user__state=UserState.ACTIVE`, исключает
   `invited|blocked|dismissed`), порядок `Lower(user__full_name), user__pk`
   (`flow.py:13–17`); следующий после `last_assignee` с переходом через конец
   и возвратом к первому при выбытии (`_next`, `flow.py:20–25`); пустая
   очередь и недоступный распределитель — владелец с признаком `fallback`,
   режим не меняется; нет ни владельца, ни распределителя — `None` → ошибка
   `flow_no_assignee` (`flow.py:118–133`). Ровно один выбор: `tasks.create`
   вызывает `tasks.services.flow.apply` один раз, а `apply` — `assign_for_task`
   один раз (`tasks.py:140`, `tasks/services/flow.py:18–26`). Системное
   основание возникает только из включённого потока проверенной группы:
   `flow_authorized` выставляется только внутри ветки `settings.enabled`
   (`tasks.py:129–144`), проверка `_allowed_assignee` заменяется проверкой
   «действующий участник группы» через `active_member`, назначенный
   исключается из `members` и `observers` без `member_is_assignee`
   (`tasks.py:145–146`). Ручная постановка по-прежнему требует
   `tasks.assign` — `test_manual_assign_still_requires_tasks_assign` даёт
   `assignee_forbidden` при `flow.enabled=False`.

2. **FR-1005, NFR-775.** Срок — `add_working_days` пакетно (2 запроса:
   настройки + особые дни с подзапросом лет), день создания не считается
   (`range(1, …)`), московская дата (`moscow_today()`), явный срок
   сохраняется (`apply` не пересчитывает при `deadline is not None`),
   исчерпание 5000 дней/15 лет — `None` → `flow_deadline_unreachable`,
   отказ откатывает курсор (`test_deadline_search_cap_raises_error` проверяет
   `last_assignee_id is None`). Перенесённый рабочий день (`workday`) и
   сокращённый (`short`) считаются рабочими, `holiday|day_off|off` — нет
   (`OFF_KINDS`, `calendar.py:24`). Недостижимая дата не подменяется.

3. **Порядок блокировок.** `tasks.create` берёт разделяемый advisory-ключ
   групп (`access.lock_groups_read()` → `_advisory(True)`) до строки группы
   (`_group_for(..., lock=True)`), затем строку потока
   (`select_for_update` в `assign_for_task`) — `tasks.py:124–126`,
   `flow.py:120`. Архив/состав/передача берут исключительный ключ до строки
   (`groups.py:164,177,190,207`, `members.py:50,65`); повышения shared→exclusive
   после захвата строки в `create` нет. Цикл «строка группы → разделяемый
   ключ» против «исключительный ключ → строка группы» снят: обе ветви берут
   advisory до строки. `test_member_change_serializes_with_assignment`
   воспроизводит сериализацию состава с назначением на отдельных соединениях.

4. **Атомарность.** Создание, запись `last_assignee` и распределение — одна
   транзакция (`@transaction.atomic` на `create`); отказ после выбора
   (`member_duplicate`) откатывает курсор
   (`test_failed_create_does_not_advance_queue`); `test_two_creates_get_next_two`
   даёт разные последовательные назначения; `test_single_candidate_concurrent_repeats_allowed`
   — повторы при одном кандидате. Временный `task.flow_fallback` — атрибут
   экземпляра, не поле БД и не сохраняется (`tasks.py:161–162`).

5. **`add_working_days`.** `loaded` выводится из ключей `special` (годы с
   особыми днями в диапазоне), что эквивалентно корректному гейту `_kind`
   для особых дней загруженных лет; незагруженный год — рабочая неделя.
   Границы: `limit` ограничен 5000 и `date.max`, `count=0` возвращает день,
   `count<0` — `ValueError`; нет запроса на день (`test_deadline_query_count_constant`
   → `counts[0] <= 2`). Существующие `day_kind`/`next_working_start` не изменены.

6. **Регрессии.** `observers` — аддитивный параметр с значением по умолчанию
   `()`, существующие вызовы `create`/`_members` не меняются; `_members`
   сохраняет прежний путь без `observers` (`tasks.py:63–76`). Создание без
   группы идёт прежним путём (`_group_for` возвращает `None`, `flow_authorized`
   остаётся `False`). Новые коды ошибок `flow_no_assignee`/`flow_deadline_unreachable`
   не дублируют существующие (`errors.py:8–10`). Регрессия пяти файлов
   (`test_tasks_create/edit/access/list`, `test_groups_tasks`) — 43/43.

## Находки

### R22-1 — низкая: `test_explicit_deadline_preserved` не падает в RED

- **Факт.** Единственный «1 passed» в red-прогоне — этот тест: он проходит
  и до, и после реализации, потому что прежний путь без потока уже сохранял
  явный срок. Red-green для него не продемонстрирован.
- **Доказательство.** `crm-work/slice022/stage2/red.log` → `30 failed, 1 passed`;
  имя теста отсутствует в списке неудач (единственный из 31);
  `backend/tests/test_task_flow_service.py:257–261`. В GREEN тест не ложен:
  `_calendar([])` и пересчёт при `deadline is None` дали бы ошибку, если бы
  поток перезаписал явный срок.
- **Требуемое исправление.** Не блокирует. Либо принять тест как «охранный»
  (допустимо), либо при следующем правке сделать его красным в RED — например,
  проверять через включённый поток, что явный срок проходит именно путь
  `apply(..., deadline=…)`.

### R22-2 — низкая: параметр `flow_authorized` в `tasks.create` мёртвый

- **Факт.** `create(..., flow_authorized=False)` объявляет параметр, но его
  значение немедленно перезаписывается `flow_authorized, fallback = False, False`;
  переданное вызывающим значение не читается. Обход прав этим не открывается
  (свойство безопасности сохранено), но параметр вводит в заблуждение.
- **Доказательство.** `backend/apps/tasks/services/tasks.py:117` (сигнатура) и
  `tasks.py:129` (сброс перед веткой потока). Тест
  `test_manual_assign_still_requires_tasks_assign` подтверждает, что внешний
  `flow_authorized=True` не обходит `_allowed_assignee`.
- **Требуемое исправление.** Удалить параметр либо оставить только как
  документированный зарезервированный аргумент контракта; комментарий уже
  поясняет, что основание возникает только из включённого потока.

### R22-3 — низкая: избыточные запросы `settings_for` в пути создания

- **Факт.** `tasks.create` берёт только `settings_for(group)["flow"]` (строку
  `TaskFlow`), но `settings_for` дополнительно вычисляет полную очередь и
  «следующего» (1 запрос `queue_for` + до 2 `active_member`), результат
  которых в создании отбрасывается. Это постоянный (не N+1) лишний расход,
  NFR-775 не нарушается — число запросов не растёт от числа участников/задач.
- **Доказательство.** `backend/apps/tasks/services/tasks.py:133` против
  `backend/apps/groups/services/flow.py:38–47` (`queue = list(queue_for(group))`,
  `next_user = … active_member(…)`). `test_assignment_query_count_constant`
  замеряет только `assign_for_task`, а не полный путь `create`.
- **Требуемое исправление.** Не блокирует. Опционально: отделить лёгкий
  `flow_for(group)` (только строка потока) от полного снимка `settings_for`
  для карточки, чтобы путь создания не читал очередь дважды.

## Проверки инструментами

- Очередь и гонки этапа 2 (RED/GREEN): `crm-work/slice022/stage2/red.log`
  (`30 failed, 1 passed`), `green.log` (`31 passed`). Повторный независимый
  прогон под общей блокировкой:
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_flow_service.py tests/test_task_flow_races.py -q'`
  → **31 passed in 57.04s**.
- Регрессия:
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_tasks_create.py tests/test_tasks_edit.py tests/test_tasks_access.py tests/test_tasks_list.py tests/test_groups_tasks.py -q'`
  → **43 passed in 52.21s**. (Сохранённый `regression.log` среза показывает
  25 passed — меньшую выборку; независимый прогон полного набора из пяти
  файлов зелёный.)
- Миграции:
  `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T --entrypoint /opt/venv/bin/python test manage.py makemigrations groups tasks --check --dry-run`
  → **No changes detected in apps 'tasks', 'groups'**.
- В тестах нет `skip`/`xfail`; шаблонных гонок этапа 3 в
  `test_task_flow_races.py` нет (только обычные создание/курсор/состав),
  как требует закрытая R23-1 плана. Точные имена тестов T-22005…T-22008
  присутствуют, добавлены два сверхплановых
  (`test_calendar_limit_inclusive_and_zero`, `test_disabled_flow_does_not_assign`),
  не противоречащих плану.
