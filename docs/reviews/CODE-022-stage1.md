---
id: REV-CODE-022-STAGE1
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-022-STAGE1; HEAD 39cb9fc120ced2946fc516480985279fc41f819d; файлы backend/apps/groups/models.py, backend/apps/groups/stand.py, backend/apps/groups/migrations/0002_task_flow.py, backend/apps/tasks/models.py, backend/apps/tasks/migrations/0008_template_group.py, backend/tests/test_task_flow_models.py
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-12-02
---

# Независимое ревью этапа 1 среза 022 (T-22001…T-22004)

## Вердикт

**Этап годен. Блокирующих и важных замечаний нет; одна находка низкой
важности (R22-1).** Проверены незакоммиченные изменения рабочего дерева
поверх HEAD `39cb9fc`, а не только сами файлы: модель, миграции, сброс
стенда и тесты сверены с подписанными SPEC-022, PLAN-022, TASKS-022
(этап 1), CONST и `docs/sdd-process.md`. RED подтверждён как падение
ожидаемого поведения (отсутствие модели/поля), GREEN — 5/5; ворота этапа
и `makemigrations --check` чисты.

Вердикт относится к объёму этапа 1 (модель, миграции, сброс). Сервисы,
очередь, срок, шаблоны, интерфейс и уведомления — следующие этапы и здесь
не проверялись.

## Находки по важности

### Низкая, R22-1: имя ограничения OneToOne из плана не материализовано

- **Факт.** PLAN-022 «Модель данных» называет ограничение «один поток на
  группу» именем `groups_taskflow_group_uniq` (OneToOne). В модели
  `TaskFlow` использован `OneToOneField`, уникальность которого Django
  создаёт неявно, без явного именованного ограничения: `sqlmigrate groups 0002`
  выдаёт `"group_id" bigint NOT NULL UNIQUE`, а `TaskFlow._meta.constraints`
  содержит только два `CheckConstraint`.
- **Доказательство.** `backend/apps/groups/models.py:87,103-111` (в `Meta`
  только `groups_flow_workdays_range` и `groups_flow_manual_distributor`);
  `docker compose … manage.py sqlmigrate groups 0002` → `"group_id" bigint
  NOT NULL UNIQUE`; `TaskFlow._meta.constraints == ['groups_flow_workdays_range',
  'groups_flow_manual_distributor']`.
- **Требуемое исправление.** Либо уточнить формулировку плана (уникальность
  неявная, имя не материализуется), либо, если имя важно по соглашению имён
  ограничений, заменить `OneToOneField` на `ForeignKey` + явный
  `UniqueConstraint(name="groups_taskflow_group_uniq")`. Функционально
  уникальность реализована и проверена (`test_one_flow_per_group` → `IntegrityError`),
  поэтому находка не блокирует этап.

## Проверка по существу

- **Модель `TaskFlow`:** `group` — `OneToOneField(Group, CASCADE,
  related_name="flow")`; `mode` — `queue|manual`, default `queue`;
  `enabled` — `BooleanField(default=False)`; `workdays` —
  `PositiveSmallIntegerField` с `MinValueValidator(1)`/`MaxValueValidator(365)`;
  `manual_distributor` — `PROTECT, null=True, blank=True`; `last_assignee` и
  `updated_by` — `SET_NULL, null=True, blank=True, related_name="+"`;
  `created_at`/`updated_at` — `default=now`. Всё соответствует PLAN-022
  «Модель данных» (строки 77–88).
- **Ограничения БД:** `groups_flow_workdays_range`
  (`workdays BETWEEN 1 AND 365`) и `groups_flow_manual_distributor`
  (`NOT enabled OR NOT (mode='manual') OR manual_distributor_id IS NOT NULL`)
  — обе проверки присутствуют в модели и миграции `groups 0002`. Обход
  `clean()` через прямой `save()` ловится этими CHECK и неявным UNIQUE
  OneToOne — подтверждено тестами через `_integrity()` (диапазон 0/366 и
  ручной режим без распределителя).
- **`clean()`:** ручной режим без распределителя — ошибка; распределитель
  обязан быть действующим участником группы (`user__state="active"`), то есть
  посторонний или уволенный отклоняются. Проверка по алиасу
  (`self._state.db or "default"`) корректна. Ограничение «распределитель —
  активный участник» по плану живёт в `clean()` и сервисе (этап 2), на уровне
  БД невыразимо без триггера — это не ослабление.
- **Миграции:** `groups 0002_task_flow` зависит от `groups 0001` и
  `swappable_dependency(AUTH_USER_MODEL)`; `tasks 0008_template_group` зависит
  от `tasks 0007` и `groups 0001`, добавляет поле `group` (`SET_NULL`,
  `related_name="task_templates"`) и индекс `tasks_template_group`. Циклов
  зависимостей нет; `makemigrations groups tasks --check --dry-run` — без
  изменений.
- **`TaskTemplate.group`:** `ForeignKey("groups.Group", SET_NULL, null=True,
  blank=True, related_name="task_templates")`; обратная связь
  `group.task_templates` проверена тестом. `SET_NULL` срабатывает только при
  физическом `delete()`; мягкое удаление (`deleted_at`) ссылку сохраняет —
  это естественное поведение модели, отдельного кода на этапе не требуется.
- **Сброс:** `apps/groups/stand.py` стирает `Group` (поток уходит каскадом
  `CASCADE`, ссылки `Task.group`/`TaskTemplate.group` обнуляются `SET_NULL`).
  `apps/tasks/stand.py` не трогает таблицы групп (`TABLES` без `groups_*`).
  Регистрация: в `INSTALLED_APPS` `apps.tasks` (строка 62) перед `apps.groups`
  (строка 63), `extensions.register` сохраняет порядок, `e2e_reset_stand.py:65`
  обходит `reversed(...)` — поэтому группы стираются первыми. Тест
  `test_stand_reset_flow_after_group` проверяет алиас `migrate`, отсутствие
  запросов к `default` (`CaptureQueriesContext`) и обнуление ссылки шаблона.
- **Тесты:** RED (`/tmp/opencode/crm022-stage1-red.log`) — 5 падений
  `ImportError: cannot import name 'TaskFlow'` и `TypeError` на аргумент
  `group` (нет поля), то есть падение именно отсутствующей модели/поля, а не
  синтаксиса. GREEN (`/tmp/opencode/crm022-stage1-green.log`) — 5 passed.
  Покрыты все пункты T-22001…T-22003: одна группа — один поток, диапазон и
  ручной режим, значения по умолчанию и `on_delete`, группа шаблона и
  `SET_NULL`, сброс. `skip`/`xfail` и ослаблений не найдено; отрицательные
  сценарии проверяют именно `IntegrityError` через вложенный `atomic`.
- **Границы этапа:** изменённые файлы — ровно шесть из перечня. `stand.py`
  изменён только докстрингом (логика уже удаляла группы; каскад добавился
  моделью). `docs/reference/sources.md` и `docs/reviews/REF-SRC.md` — эталонный
  реестр и его отчёт фазы справки (SRC-808…815, REV-SPEC-022), не код этапа 1.
  Подписанные документы `specs/022-task-flows/{spec,plan,tasks}.md` (статус
  «утверждён») не тронуты. Стиль и соглашения соблюдены: русские `verbose_name`,
  `default_permissions = ()`, именованные ограничения/индексы, отложенный импорт
  моделей в `stand_reset`.

## Ворота и доказательства

Выполнено независимо (мои прогоны, под общей блокировкой
`crm-work/slice020/test.lock`, БД не занималась параллельно):

- `tests/test_task_flow_models.py -q` — **5 passed in 38.61s**.
- Ворота `tests/test_groups_models.py tests/test_tasks_models.py
  tests/test_tasks_stand.py -q` — **22 passed in 44.90s** (регрессии нет).
- `manage.py makemigrations groups tasks --check --dry-run` — **No changes
  detected in apps 'tasks', 'groups'** (расхождений модели и миграций нет).
- `manage.py sqlmigrate groups 0002` и интроспекция модели — подтверждают
  состав ограничений и отсутствие именованного `groups_taskflow_group_uniq`
  (см. R22-1).

## Что не проверялось

Сервисы потока, очередь, расчёт срока, шаблоны, интерфейс, уведомления и
браузерные сценарии — этапы 2–5. Проверка подписи и статусов документов —
повторно не сверялась с `sdd.py` (подписанные документы уже прошли
REV-SPEC-022/REV-PLAN-022/REV-TASKS-022). Мутационное изменение кода не
выполнялось; разрешена запись только этого отчёта. Код, проверяемые документы,
HANDOFF и состояние стенда не изменялись.
