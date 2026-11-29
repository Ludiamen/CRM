---
id: REV-CODE-017-3
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-017-stage3 sha256:dd5333524e14fcbd70dc47f84ebecff051a4c530cb164897669e96eb848bee2b
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 017, этап 3

Вердикт: «годен» (открытых низких находок — 1).

Модель-ревьюер — `deepseek/deepseek-v4-pro`. Проверены изменения этапа 3 (T-17007…T-17009) поверх базы
`44576cc` (HEAD). Отпечаток в `проверяет` — sha256 конкатенации `git diff 44576cc` по пяти изменённым файлам
плюс полный текст нового `test_tasks_subtasks.py`. Тесты с БД не запускались: их прогнал оркестратор. Код не
менялся; записан только этот отчёт.

## Состав изменений

| Файл | Статус | Содержание |
|---|---|---|
| `backend/apps/tasks/services/tasks.py` | изменён | `create_subtask`: блокировка родителя, `visible` + `can_edit_fields`, связь и служебный аудит |
| `backend/apps/tasks/services/card.py` | изменён | `visible_relations`: пакетная выборка доступного родителя и детей |
| `backend/apps/tasks/services/errors.py` | изменён | код `task_parent_missing` |
| `backend/apps/tasks/audit_labels.py` | изменён | действие `tasks.subtask_linked`, поле `parent_id`, тип `tasks.subtask_link` |
| `backend/tests/test_tasks_subtasks.py` | новый | права, назначение, видимость, статусы, гонка, аудит, эффекты создания |
| `backend/tests/test_tasks_audit.py` | изменён | подписи в тесте `audit_labels` |

## Проверено и верно

- **Эквивалентность пакетной видимости обычным правам.** `visible_relations` строится на
  `task_list._base(viewer)` (`card.py:7–18`), а `_base` использует `_visible` из `list.py:22–33` — то же правило,
  что и `access.visible` (`access.py:45–56`). Сверено по первичному коду: автор/исполнитель/участник совпадают
  (`Q(author=viewer) | Q(assignee=viewer) | Q(members__user=viewer)` ↔ `viewer.pk in (author_id, assignee_id)` +
  `_is_member`), а «управляемые узлы» совпадают — `manages(viewer, person)` = `managed_units(viewer) &
  units_of(person)` (`structure.py:361–378, 206–211`) эквивалентно `author_id__in=subtree_member_ids(...)` /
  `assignee_id__in=…` (`structure.py:186–203`), включая вложенные узлы и исключение уволенных. Удалённые
  отсекаются `deleted_at__isnull=True` в обоих местах. Пакетная и построчная видимость эквивалентны.
- **Транзакция.** `create_subtask` — `@transaction.atomic` (`tasks.py:124`); родитель берётся
  `select_for_update().filter(deleted_at__isnull=True)` до проверки `visible` и `can_edit_fields`
  (`tasks.py:125–129`). `create` (вложенный `atomic`) ставит событие `task_created` через `bus.publish` →
  `transaction.on_commit`, то есть обработчики видят связь только после фиксации внешней транзакции, когда
  `parent` уже сохранён. Служебный аудит пишется в той же транзакции (`tasks.py:133–137`).
- **Гонка.** `test_create_and_delete_lock_parent` — реальный коммит (`django_db_blocker.unblock()`), второй поток
  на потоколокальном соединении с `lock_timeout`. При `delete_first` создание после удаления родителя даёт
  `task_parent_missing` (ребёнок не создаётся); при `create_first` ребёнок создан, родитель мягко удалён, связь
  остаётся (`:141–188`). Без `select_for_update` тест бы не прошёл — блокировка реально проверяется.
- **Служебный аудит.** `tasks.subtask_linked` пишется с `object_type="tasks.subtask_link"`, `object_id=child.pk`,
  `before={"parent_id": None}`, `after={"parent_id": parent.pk}` (`tasks.py:134–136`). Лента карточки фильтрует
  `object_type="tasks.task"` (`tasks.py:242`), поэтому связь не попадает в историю обеих задач; это подтверждено
  `test_relation_audit_persists_outside_task_feed` (`:103–113`).
- **Эффекты создания.** `test_create_side_effects_do_not_expose_parent` (`:116–139`) проверяет: `reminders.plan`
  видит `parent_id=None`, уведомление `tasks.assigned` и событие `task_created` не содержат родителя (payload —
  только `id`/`author_id`/`event_id`).
- **Права и назначение.** `test_observer_cannot_create_even_for_self` и `test_assignment_rules_apply` закрывают
  FR-950 (наблюдатель не создаёт даже на себя; SPEC-009 назначение применяется). `test_statuses_independent` —
  статусы родителя и подзадачи независимы. `test_child_can_be_parent` и `test_relations_filter_both_directions` —
  цепочка и двусторонняя видимость.
- **Регрессия.** Модули ворот T-17009 (`test_tasks_subtasks`, `test_tasks_visibility`, `test_tasks_create`,
  `test_sd_012_tasks`, `test_calendar_meeting_tasks`) существуют; прогон под блокировкой выполнил оркестратор.

## Находки

| № | тяжесть | что не так | где (файл:строка) | почему важно | что исправить |
|---|---|---|---|---|---|
| 1 | низкая | `visible_relations` опирается на приватный `task_list._base` без пометки о намеренной зависимости. Переиспользование `_base` верно (гарантирует эквивалентность видимости связей видимости списка), но приватная точка стыка хрупка: при переименовании/изменении `_base` карточка молча сломается. | `backend/apps/tasks/services/card.py:7` | Связывание через подчёркнутый метод не отражает намерения и не защищено; будущая правка `list.py` может изменить видимость связей без сигнала. | Вынести публичную функцию (например, `list.visible_queryset(viewer)`), на которую ссылается и `rows`, и `visible_relations`, либо добавить комментарий-контракт о зависимости. |

## Что не проверялось

- Тесты с БД (`test_tasks_subtasks`, `test_tasks_visibility`, `test_tasks_create`, `test_sd_012_tasks`,
  `test_calendar_meeting_tasks`) не запускались — их прогнал оркестратор; здесь выполнена только статическая сверка.
- Действительное поведение гонки под PostgreSQL (таймауты, блокировки) не наблюдалось вживую — оценено по коду.
- Браузерный проход, e2e, нагрузка — этап 4; не выполнялись.

Путь отчёта: `docs/reviews/CODE-017-stage3.md`. Вердикт: **годен**. Открытых находок: высокая — 0,
средняя — 0, низкая — 1; всего 1.
