---
id: REV-CODE-023-STAGE1
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-023-STAGE1; HEAD 9f655b627a484d46723276332c1978cae0f21314; файлы backend/apps/tasks/models.py, backend/apps/tasks/migrations/0009_task_links.py, backend/apps/tasks/stand.py, backend/tests/test_task_links_models.py
исполнитель: DeepSeek V4.1 Flash 1017 (deepseek/deepseek-flash)
дата: 2026-12-02
---

# Ревью этапа 1 среза 023 (T-23001…T-23003)

## Вердикт

**Этап годен.** Блокирующих и важных находок нет; две находки низкой
важности (R23S1-1, R23S1-2) касаются документации и полноты старого теста,
а не поведения этапа. Модель, миграция, сброс и шесть тестов соответствуют
подписанным SPEC-023, PLAN-023 и TASKS-023 (этап 1); ворота и
`makemigrations --check` чисты.

Вердикт относится только к этапу 1. Сервисы связей и цикла, карточка,
Гант, права, журнал, браузер и нагрузка — этапы 2–5, здесь не проверялись.

## Отдельное поручение владельца (исключение из правила ревью)

По правилу проекта ревьюер должен быть другого семейства и не ниже класса
автора; DeepSeek Flash для этой роли не используется. Владелец отдельно
поручил данное ревью модели `DeepSeek V4.1 Flash 1017` (2026-12-02).
Это исключение: отчёт не выдаётся за полноценное независимое ревью класса
автора, а его выводы ограничены фактической сверкой по первичным данным.
При сомнении в архитектурных решениях требуется ревьюер штатного класса.

## Проверенная редакция и основания

HEAD `9f655b627a484d46723276332c1978cae0f21314` («Срез 023: спека, план и
задачи подписаны»). Штатной командой `python3 tools/sdd.py отпечаток`
подтверждены подписанные отпечатки:

- SPEC-023 — `0874c58ac5ab4902413296c212b66df714163ae8904d4aad4c24b6c112c1162b`;
- PLAN-023 — `9bc87cbc6f0746d67db3cdf94b807bdaf94f80495596b95231b0aec1ce65a820`;
- TASKS-023 — `f082db29b245a5d71526add1f2c1360d4646bf6bfe191103328f8303047e50e5`.

`python3 tools/sdd.py проверить` — 276 документов, 0 ошибок,
0 предупреждений. `git diff --check HEAD` — чисто.

## Находки

### R23S1-1 — Low: устаревший докстринг `tasks/stand.py`

- **Факт.** Докстринг перечисляет стираемые таблицы без `TaskLink` и
  утверждает «На задачи никто не ссылается». После появления `TaskLink`
  на задачу ссылаются два внешних ключа, поэтому второе утверждение
  неверно, а перечень неполон.
- **Доказательство.** `backend/apps/tasks/stand.py:4-7,12-14`; фактический
  `TABLES` и удаление содержат `tasks_tasklink` (`:40`, `:90`).
- **Исправление.** Добавить `TaskLink` в перечень докстринга и заменить
  фразу «На задачи никто не ссылается» на описание каскада/порядка
  удаления связей. Поведение не меняется; находка не блокирует этап.

### R23S1-2 — Low (optional): старый тест сброса не знает о `TaskLink`

- **Факт.** T-23002 требует обновить `tests/test_tasks_stand.py`, только
  если список таблиц проверяется точно. Этот тест использует собственный
  кортеж `TABLES` (`backend/tests/test_tasks_stand.py:26-27`) и не сверяет
  его с `apps.tasks.stand.TABLES`; `TaskLink` там отсутствует. Поэтому
  условие T-23002 формально не сработало, а новый сброс проверен отдельным
  `test_stand_removes_links`.
- **Доказательство.** `backend/tests/test_tasks_stand.py:26-27,93,204`;
  `backend/tests/test_task_links_models.py:115-135`; прогон ворот — 20 passed.
- **Исправление (необязательное).** Для полноты регрессии добавить
  `TaskLink` в локальный `TABLES` и в данные `_stand_data` этого теста.
  Текущее покрытие этапа достаточно; блокировки нет.

### R23S1-3 — Info: индекс `tasks_link_task` дублирует префикс уникального

- **Факт.** `UniqueConstraint(task, depends_on)` создаёт индекс с ведущей
  колонкой `task`; отдельный `Index(fields=["task"])` избыточен. При этом
  PLAN-023 и T-23001 прямо требуют оба индекса (`depends_on` и `task`),
  поэтому реализация плану соответствует.
- **Доказательство.** `backend/apps/tasks/models.py:90,95-98`;
  `specs/023-task-gantt/plan.md` («Модель данных», индексы `depends_on` и
  `task`); `TASKS-023` T-23001.
- **Действие.** Не требуется в рамках этапа. Если позже понадобится
  сократить индексы, это изменение плана, а не дефект реализации.

## Проверка по существу

- **Модель.** `TaskLink` (`backend/apps/tasks/models.py:72-98`): `task` —
  FK `Task`, CASCADE, `outgoing_links`; `depends_on` — FK `Task`, CASCADE,
  `incoming_links`; `type` — `CharField(max_length=2)` с четырьмя типами
  `ss|sf|fs|ff`, подписи совпадают со SPEC/PLAN, default `fs`; `created_by` —
  FK `core.User`, PROTECT; `created_at` — `DateTimeField(default=now)`.
  `Meta.default_permissions = ()`. Ограничения: `tasks_link_pair_uniq`
  (`task, depends_on` без типа), `tasks_link_not_self`
  (`task != depends_on`), `tasks_link_type_valid` (белый список четырёх
  значений). Индексы `tasks_link_depends_on` и `tasks_link_task`; все имена
  короче 30 символов. Состав и имена совпадают с PLAN-023/T-23001.
- **Миграция.** `backend/apps/tasks/migrations/0009_task_links.py` —
  `CreateModel TaskLink`; зависит от `tasks 0008_template_group` и
  `swappable_dependency(AUTH_USER_MODEL)`, то есть создаётся после
  требуемой миграции. Перенесены все поля, `default_permissions=()`,
  три ограничения и два индекса; порядок и имена сохранены. Тестовая база
  создаётся через миграции (`backend/tests/conftest.py:22-38`), поэтому
  миграция фактически применяется в прогоне.
- **Каскад и PROTECT.** Физическое удаление `Task` с любого конца удаляет
  связь (`CASCADE`); удаление автора связи блокируется (`PROTECT`).
  Мягкое удаление задачи (`deleted_at`) связь сохраняет — это соответствует
  PLAN-023: скрытие и запрет новых связей выполняет сервис этапа 2.
  Проверено `test_cascade_on_task_delete` (оба конца) и
  `test_unique_pair_and_not_self` (`ProtectedError`).
- **Права.** Стандартных `add/change/delete/view` прав у `TaskLink` нет:
  `default_permissions=()` есть и в модели, и в миграции; тест проверяет
  отсутствие строк `Permission` для `tasks.tasklink` в базе, созданной
  миграциями (`test_no_default_permissions`).
- **Сброс.** `tasks/stand.py`: `tasks_tasklink` добавлен в `TABLES` до
  `tasks_task` (`:40-41`), `TaskLink` импортируется и удаляется до `Task`
  (`:64-67,87-91`). `test_stand_removes_links` проверяет удаление связей и
  задач через алиас `migrate`, сохранение автора и отсутствие запросов к
  `default`; `test_indexes_and_stand_table` — наличие таблицы и порядок.
- **Тесты.** В `backend/tests/test_task_links_models.py` ровно шесть
  функций, покрывающих T-23001…T-23003: `test_unique_pair_and_not_self`,
  `test_default_type_and_choices`, `test_cascade_on_task_delete`
  (параметризация по двум концам), `test_indexes_and_stand_table`,
  `test_no_default_permissions`, `test_stand_removes_links`. Маркеров
  `skip`/`xfail`, `pytest.skip` и ослабленных проверок нет; отрицательные
  сценарии ожидают `IntegrityError`/`ProtectedError` через вложенный
  `atomic`, не отравляя внешнюю транзакцию.
- **RED/GREEN.** `crm-work/slice023/stage1/red.log`: 7 failed, 13 passed
  (все падения — отсутствие модели `tasks.TaskLink`: `KeyError: 'tasklink'`
  и `RuntimeError: модель tasks.TaskLink ещё не реализована`), то есть RED
  по ожидаемой причине. `green.log`: 20 passed. Хронология файлов
  согласуется: тест (17:46), RED (17:47), модель/миграция/сброс (17:48),
  GREEN (17:49). Скипов в логах нет.
- **Границы этапа.** `git diff --name-only HEAD` — только
  `backend/apps/tasks/models.py` и `backend/apps/tasks/stand.py`; новые
  файлы — `migrations/0009_task_links.py`, `tests/test_task_links_models.py`
  и логи `crm-work/slice023/stage1/`. Подписанные SPEC/PLAN/TASKS
  относительно HEAD не изменены, прочих изменений кода и тестов нет.

## Ворота и доказательства (мои прогоны)

Все команды выполнены под общей блокировкой
`../crm-work/slice005/stage2/test.lock`; параллельных прогонов по БД не
запускалось.

- `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_links_models.py tests/test_tasks_models.py tests/test_tasks_stand.py -q`
  — **20 passed in 43.47s**, exit 0. Регрессии по моделям задач и старому
  сбросу нет.
- `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T --entrypoint /opt/venv/bin/python test manage.py makemigrations tasks --check --dry-run`
  — **No changes detected in app 'tasks'**, exit 0. Модель и миграция
  согласованы.

## Что не проверялось

- Этапы 2–5: `services/links.py`, права/цикл/журнал, карточка, Гант,
  E2E, браузеры, нагрузка, приёмка `acceptance.md`.
- Обратная пара на уровне БД: этап 1 по плану закрепляет уникальность
  только направленной пары; запрет обратной пары и циклов — сервис этапа 2
  (`test_self_reverse_and_duplicate_rejected`). Это не дефект этапа 1.
- Реальный сброс стенда и миграция на боевой/приёмочной базе не
  запускались; проверены только тестовая БД и `--check --dry-run`.
- Мутационное тестирование и ревью штатного класса не выполнялись.
  Код, тесты, SPEC/PLAN/TASKS, HANDOFF и стенд не изменялись; создан
  только этот отчёт.
