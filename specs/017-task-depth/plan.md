---
id: PLAN-017
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-017, CONST, ADR-0024, SPEC-009
основан_на: SPEC-017 sha256:4b6a4b1bb79c429624cb6bcb47258eb5d22af177b01041fb7714e07b06ae9818
подпись: Максим | 2026-11-29T20:01+03:00 | sha256:f91aba510a78fd046535937b50a4e15273840ff92a3641d324d59f0c130adef0
---

# План среза 017: чек-листы и подзадачи

**Цель:** реализовать CAP-45 в карточке задачи согласно SPEC-017.

**Архитектура:** модели, сервисы и карточка остаются в `apps.tasks`. Подзадача —
существующая `Task` с необязательным родителем. Чек-листы принадлежат одной
задаче. Запись проходит через сервис с повторной проверкой прав и аудитом.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright; новых зависимостей нет.

## Общие ограничения

- Права назначения и доступ к каждой задаче — по SPEC-009. Редактор родителя
  не получает доступа к дочерней задаче от факта связи. Настройки ролей не меняются.
- Статусы независимы. Перенос существующей задачи, ручная перестановка и
  вложенность пунктов не входят. Чужие модели не импортируются.
- Аудит дописывается в той же транзакции; изменения состояния без фактической
  разницы не журналируются. Секреты и реальные персональные данные в тесты не входят.
- Сначала утверждение плана, затем документ TASKS-017 с точными тестами;
  исполнение после прохождения ворот. Общая БД — последовательные прогоны
  под общей блокировкой; длительные прогоны — через `systemd-run --user`.

## Этапы и проверки

### 1. Хранение и жизненный цикл — FR-948, FR-951, FR-952

- `backend/apps/tasks/models.py`, миграция после `0002_ticket_number`:
  `Task.parent` — nullable self-FK `SET_NULL` при физической очистке;
  обратная связь `subtasks`. Миграция не заполняет родителя для старых строк.
  `TaskChecklist(task, title)` и `TaskChecklistItem(checklist, title, done)`
  с каскадом от задачи и списка. Пункты выводятся по возрастающему PK
  внутри списка; добавление сериализовано блокировкой задачи.
- Проверить `backend/apps/tasks/services/retention.py` и обновить
  `backend/apps/tasks/stand.py`: очистка списков и пунктов не оставляет
  сирот, физическая очистка родителя не удаляет подзадачу.
- RED → GREEN: `backend/tests/test_tasks_depth_models.py` —
  `test_old_task_without_parent`, `test_purging_parent_keeps_child`,
  `test_deleting_checklist_cascades_items`; дополнить проверки сброса.

### 2. Сервисы чек-листов — FR-948, FR-949, FR-952, NFR-760

- Новый `backend/apps/tasks/services/checklists.py`: `create_checklist(actor,
  task_id, *, title)`, `rename_checklist(actor, task_id, checklist_id, *, title)`,
  `delete_checklist(actor, task_id, checklist_id)`, `add_item(actor, task_id,
  checklist_id, *, title)`, `rename_item(actor, task_id, item_id, *, title)`,
  `delete_item(actor, task_id, item_id)`, `set_item_done(actor, task_id,
  item_id, *, done)`. Создание/изменение возвращает соответствующую модель,
  удаление — `None`. Название обрезается по краям, обязательно, максимум
  300 символов; пустое или слишком длинное значение отклоняется.
- Мутации сначала блокируют строку задачи (`select_for_update` внутри `atomic`),
  перечитывают активность и права, затем ищут дочернюю запись только в этой
  задаче. Для состава списка и пункта требуется `access.can_edit_fields`;
  для отметки — то же право либо `actor.pk == task.assignee_id`.
  `can_change_status` для отметок не используется.
  Отметку задавать явным значением `done`, без переключения по
  текущему значению. При удалении/переназначении задачи её изменяющие
  сервисы тоже перечитывают строку под той же блокировкой.
- В `backend/apps/tasks/audit_labels.py` зарегистрировать подписи событий;
  для `object_type=tasks.task`, `object_id=task.pk`:
  `tasks.checklist_created`, `tasks.checklist_renamed`, `tasks.checklist_deleted`,
  `tasks.checklist_item_added`, `tasks.checklist_item_renamed`,
  `tasks.checklist_item_deleted`, `tasks.checklist_item_marked`.
  Журнал содержит идентификаторы списка/пункта и фактически изменённые поля
  до/после.
- RED → GREEN: `backend/tests/test_tasks_checklists.py` —
  `test_checklist_permissions_and_assignment_change`,
  `test_item_wrong_task_is_hidden`, `test_duplicate_mark_audits_once`,
  `test_mark_all_keeps_task_status`, `test_delete_and_mark_cannot_restore_item`.
  Гонки — `TransactionTestCase` с отдельными соединениями PostgreSQL.

### 3. Подзадачи — FR-950, FR-951, FR-952, NFR-760

- В `backend/apps/tasks/services/tasks.py` добавить `create_subtask(actor,
  parent_id, *, title, assignee, description="", deadline=None, members=())`
  с возвратом `Task`. Блокировать строку родителя до проверки
  `access.can_edit_fields`; при недоступном родителе задача не создаётся.
  Использовать существующий `create` для валидации и назначения, затем
  сохранить связь в той же внешней транзакции. Не передавать исключение
  назначения из сценария заявки. Интеграции продолжают пользоваться `create`.
  Шина публикует через `on_commit`. Синхронные планирование напоминаний
  и постановка уведомлений внутри `create` не читают родителя и не включают
  сведения о нём в payload; проверить это регрессией.
- Аудит связи: `tasks.subtask_linked`, `object_type=tasks.subtask_link`,
  `object_id=child.pk`, до — `parent_id=null`, после — `parent_id=parent.pk`.
  Событие добавляется только в служебный аудит в той же транзакции,
  вне потока карточки `tasks.task` обеих задач; идентификаторы сторон
  не дублируются в других событиях карточек, уведомлениях и их payload.
- В `backend/apps/tasks/services/card.py` добавить `visible_relations(viewer,
  task)` для прямых связей: возвращает доступного родителя или `None` и
  список доступных активных детей. Применять действующие правила доступа и
  использовать пакетную выборку вместо запроса на каждого ребёнка.
- RED → GREEN: `backend/tests/test_tasks_subtasks.py` —
  `test_observer_cannot_create_even_for_self`, `test_assignment_rules_apply`,
  `test_relations_filter_both_directions`, `test_child_can_be_parent`,
  `test_statuses_independent`, `test_parent_deleted_before_create_is_rejected`,
  `test_create_and_delete_lock_parent`, `test_create_side_effects_do_not_expose_parent`.
  При гонке допустимо создание до
  удаления; после удаления родителя новый ребёнок не создаётся.

### 4. Карточка и приёмка — FR-948…FR-952, NFR-760

- `backend/apps/tasks/urls.py`, новый `backend/apps/tasks/views/depth.py`,
  `backend/apps/tasks/views/pages.py`, `backend/templates/tasks/_card.html`:
  разделы чек-листов и прямых связей, `POST` с CSRF для мутаций,
  форма подзадачи в контексте родительского URL. Повторно использовать
  валидацию обычной формы. Невидимая или удалённая задача/запись — как
  ненайденная; видимая задача без права записи — отказ. Проверить полную
  страницу и HTMX, доступ с клавиатуры и отсутствие вложенных форм.
- RED → GREEN: `backend/tests/test_tasks_depth_views.py` —
  `test_hidden_links_absent_from_html`, `test_relation_audit_not_in_either_card`,
  `test_direct_post_cannot_bypass_rights`,
  `test_plain_and_htmx_card`, `test_legacy_list_card_boards`; добавить
  `backend/tests/e2e/test_t17_task_depth.py` по трём сценариям приёмки.
- После каждого этапа — целевые тесты в штатном тестовом контейнере,
  затем ревью этапа и коммит. В конце — полный серверный прогон, проверка
  миграций и браузерный проход на стенде с синтетическими данными.
  Зафиксировать результаты и ограничения в отчёте.

## Фокус ревью

- Права после переназначения — тест этапа 2.
- Подмена идентификатора пункта чужой задачи — тест этапа 2.
- Удаление списка одновременно с отметкой — тест этапа 2.
- Потеря доступа к одной стороне связи и удаление родителя в гонке — этап 3.
- В исходном HTML и HTMX нет скрытых номеров, ссылок или счётчиков — этап 4.
