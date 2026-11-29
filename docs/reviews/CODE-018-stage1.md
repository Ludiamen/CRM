---
id: REV-CODE-018-1
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-018-stage1 sha256:ebc662a197143c8ed7ebfa0216e7791e0a494f5fa98922c4f0dfe165399f8523
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 018, этап 1

Вердикт: «годен» (открытых низких находок — 2).

Модель-ревьюер — `deepseek/deepseek-v4-pro`. Проверены изменения этапа 1 (T-18001…T-18004) поверх базы
`9f8e2a6` (HEAD). Отпечаток в `проверяет` — sha256 конкатенации `git diff 9f8e2a6` по изменённым файлам
плюс полный текст трёх новых файлов (`0004_task_templates.py`, `services/templates.py`,
`test_task_templates.py`). Тесты с БД не запускались: их под общей блокировкой прогнал оркестратор.
Код и документы не менялись; записан только этот отчёт.

## Состав изменений

| Файл | Статус | Содержание |
|---|---|---|
| `backend/apps/tasks/models.py` | изменён | `TaskTemplate`, `TaskTemplateMember` (+`_id` и индексы/ограничение) |
| `backend/apps/tasks/migrations/0004_task_templates.py` | новый | миграция после `0003_task_depth` |
| `backend/apps/tasks/services/templates.py` | новый | сервис личных шаблонов: доступ, снимок, создание, удаление, копия чек-листов |
| `backend/apps/tasks/services/errors.py` | изменён | пять текстов `template_*` |
| `backend/apps/tasks/audit_labels.py` | изменён | три действия и тип `tasks.template` |
| `backend/apps/tasks/stand.py` | изменён | `TABLES` и порядок удаления шаблонов до задач |
| `backend/tests/test_task_templates.py` | новый | семь тестов моделей/сервисов/аудита |
| `backend/tests/test_tasks_audit.py` | изменён | сверка меток трёх действий и типа |
| `backend/tests/test_tasks_stand.py` | изменён | создание и проверка сброса шаблона и участника |

## Проверено и верно

- **Личный доступ.** `visible_templates` фильтрует по `owner=actor` и `deleted_at__isnull`, доступен только
  при `_can_use` (`state == UserState.ACTIVE` и `"tasks.use" in permissions.permissions_of(actor, fresh=True)`).
  `get_template` берёт строку из этого же набора, поэтому чужой ID и отсутствующий ID отвечают одинаково
  (`template_missing`) — как требует SPEC-018 FR-953. `save_template` для нового шаблона явно проверяет
  `_can_use` (`template_forbidden`), для существующего — через `get_template`. Тесты
  `test_only_owner_with_tasks_use` (включая снятие ролей и свежий пересчёт прав) и
  `test_save_from_hidden_card_is_not_found` это закрепляют.
- **Снимок.** `_checklist_snapshot` принимает строго `{title, items:[строка…]}` (ровно два ключа, строки
  валидируются `checklists._title` 1–300), то есть отметки `done` и прочие поля не переносятся.
  `save_from_task` берёт только `title/description/assignee/category`, соисполнителей (`COEXECUTOR`) и
  названия чек-листов/пунктов — без срока, статуса, родителя, наблюдателей, файлов, комментариев и связей
  (FR-954). `test_snapshot_drops_state_deadline_and_links` проверяет, что созданная из шаблона задача
  `status="new"`, `deadline is None`, `parent_id is None`, а пункт создаётся `done=False`.
- **Исключение пользовательского текста из аудита шаблона.** `save_template` пишет
  `after={"changed_fields": [...]}` — только имена полей, без значений; `delete_template` — `after={"deleted": True}`.
  Ни название, ни описание в журнал не попадают. `test_template_audit_excludes_user_text` это проверяет
  по `str(row.after)`. Действия `tasks.template_created/updated/deleted` и тип `tasks.template` внесены в
  `audit_labels` и в тест полноты меток.
- **Атомарность.** `save_template`, `save_from_task`, `delete_template`, `create_task_from_template` —
  `@transaction.atomic`. Ручное создание вызывает `tasks.create` и `copy_checklists` внутри одной внешней
  транзакции; отказ на копии списков откатывает и задачу. `test_copy_failure_rolls_back` (monkeypatch
  `checklists.add_item`, подъём `RuntimeError` после записи) проверяет, что задачи и чек-листа не остаётся.
- **Реальное поведение существующих сервисов.** `create_task_from_template` строит `fields` из шаблона и
  одноразовых `OVERRIDABLE`-поправок и передаёт в настоящий `tasks.create`: проверка назначения
  (`_allowed_assignee` → `can_set_task`), `_active(assignee)`, очистка срока (`_clean_deadline`). Тест
  `test_manual_create_uses_task_rules` подтверждает `assignee_forbidden` (чужому) и `deadline_past`
  (прошедший срок), а также что поправка `title` не трогает исходный шаблон. Копия идёт через настоящие
  `checklists.create_checklist`/`add_item` (повторная проверка права и аудит). `test_instances_have_independent_checklists`
  доказывает независимость отметок между двумя созданными задачами и неизменность `checklist_data` шаблона.
- **Сброс.** `stand.py`: `TABLES` дополнен `tasks_tasktemplatemember`, `tasks_tasktemplate` перед таблицами
  задач, а цикл удаления — `TaskTemplateMember`, `TaskTemplate` перед `Task`. Участник шаблона (CASCADE) и
  сам шаблон (PROTECT на `User`, не на `Task`) стираются без сирот. `test_tasks_stand.py` создаёт шаблон и
  участника и проверяет их отсутствие после `stand_reset`.

## Находки

| № | тяжесть | что не так | где (файл:строка) | почему важно | что исправить |
|---|---|---|---|---|---|
| 1 | низкая | `copy_checklists` вызывает `checklists.create_checklist`/`add_item` по одному списку и пункту, а каждая из них через `_locked_task` делает свой `select_for_update` задачи и повторную проверку `visible`/`can_edit_fields`. Повторная проверка верна (защита в глубину), но даёт N+1 блокировку строки задачи на больших шаблонах. | `backend/apps/tasks/services/templates.py:134–139` | На шаблонах с десятками пунктов создание делает лишние round-trip и блокировки, хотя задача только что создана в той же транзакции и заведомо доступна автору. | Внутренний путь копирования, не открывающий строку задачи на каждый пункт (например, добавить `copy_checklists` в `checklists` с одним `select_for_update` и прямым созданием), либо принять как осознанную цену защиты. |
| 2 | низкая | `_checklist_snapshot` валидирует и пункт, и название списка через `checklists._title`, который поднимает `TasksError("checklist_title_range", "title")`: при длинном/пустом названии **пункта** ошибка придёт с полем `title`, а не `items`. | `backend/apps/tasks/services/templates.py:46–47` | Форма подсветит не то поле (название списка), что собьёт пользователя при ошибке в пункте. | Поднимать для пунктов ошибку с полем `items` (например, свой обработчик в `templates` или параметр поля в `_title`). |

## Что не проверялось

- Тесты с БД (`test_task_templates`, `test_tasks_stand`, `test_tasks_audit`, `test_tasks_create`,
  `test_tasks_checklists`) не запускались — их прогнал оркестратор под общей блокировкой; здесь выполнена
  только статическая сверка.
- `makemigrations tasks --check --dry-run` не выполнялся (сверка миграции с моделями — ручная, поле за полем;
  расхождений не найдено).
- Поведение фоновых запусков, расписаний и интерфейса — этапы 2–4; не выполнялись.
- Откат миграции на копии базы и проверка существующих данных срезов 001–017 не выполнялись.

Путь отчёта: `docs/reviews/CODE-018-stage1.md`. Вердикт: **годен**. Открытых находок: высокая — 0,
средняя — 0, низкая — 2; всего 2.
