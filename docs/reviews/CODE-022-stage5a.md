---
id: REV-CODE-022-STAGE5A
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-022-STAGE5A; HEAD dcfdb4b051d72a62c4ed921e27f14b1808611b62; файлы backend/apps/tasks/notify_kinds.py, backend/apps/tasks/tasks.py, backend/apps/tasks/services/tasks.py, backend/apps/tasks/services/template_runs.py, backend/apps/notify/services/dispatch.py, backend/tests/test_task_flow_notifications.py, backend/tests/test_notify_catalog.py, backend/tests/test_notify_catalog_2.py, backend/tests/test_notify_prefs.py, backend/tests/test_messenger_notify_2.py, backend/tests/test_tasks_notify.py, backend/tests/test_messenger_deploy.py
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-12-02
---

# Ревью этапа 5a среза 022 (T-22016: уведомления)

Автор кода — `openai/gpt-6.1-sol`; ревьюер — `deepseek/deepseek-v4-pro`,
другое семейство, не ниже класса автора. По решению владельца 2026-11-28
это независимое ревью.

## Вердикт

**Участок годен.** Открытых находок нет. Находка R22-1 из версии 1 (жёсткий
счётчик 56 в `test_messenger_deploy.py`) закрыта: счётчик обновлён до 57,
точечный прогон зелёный. Механика уведомлений (`tasks.flow_no_assignee`,
`create_once`, fallback в `tasks.create` и `template_runs`) корректна; основная
выборка этапа зелёная, миграции `groups tasks` чистые. Блокер исполнителя —
дрейф `instructions.InstructionReminder.stage` — подтверждён как существовавший
до среза и к 022 не относящийся.

## Что проверялось и подтверждено по первичным данным

1. **FR-1010, NFR-779 (вид).** `tasks.flow_no_assignee` зарегистрирован в
   `notify_kinds.KINDS` с order 218, названием «В потоке некому назначить
   задачу», модулем «Задачи», каналами по умолчанию `("portal", "email")`,
   `available` = право `tasks.use`, `still_relevant` = существующее
   `notify_rules.still_relevant`, `external_text` = «В потоке некому назначить
   задачу» (постоянный, без названия/описания/ФИО), `external_text_of` = None,
   событий шины нет (`notify_kinds.py:10–19,33–37`). Внешний канал использует
   `kinds.external_text(kind, object_ref)` → константа (`delivery.py:89–94`,
   `mail.py:105`), номер задачи во внешний текст не попадает; портальный текст
   `«…: №<pk>»` — как у всех видов задач (устоявшийся образец `tasks.py:24–25`).
   Подтверждено `test_external_text_has_no_task_title`,
   `test_kind_available_to_staff_and_still_relevant_follows_task`.

2. **Не подавление видов и отсутствие дублей.** `tasks.assigned` и
   `tasks.flow_no_assignee` — разные коды; `create`/`create_once` склеивают по
   коду, поэтому один вид не подавляет другой. Назначение владельцу при
   резерве даёт оба вида владельцу; владелец=автор получает только
   `flow_no_assignee` (из `assigned` автор исключён фильтром
   `user.pk != actor.pk`, `tasks.py:180–183`). Подтверждено
   `test_assignment_to_owner_sends_both_kinds_once` (параметризация
   `own ∈ {False, True}`).

3. **`create_once` (dispatch).** `@transaction.atomic`; берёт тот же
   advisory-замок `_lock_coalesce` до чтения `seen`; `seen` — все записи
   `(user_id, object_ref)` вида (включая прочитанные), в отличие от `_unread_notes`;
   затем фильтр pending и `create(kind, pending)`. Замок держится до конца
   внешней транзакции, поэтому гонки «два одновременных create_once одного
   (user, object_ref)» нет; дедупликация по ключу `(user_id, object_ref)` не
   подавляет разных получателей с одинаковым `object_ref`; пустой `pending` →
   `create` возвращает `[]`. Обычная `dispatch.create` не изменена.
   Подтверждено `test_no_duplicate_flow_no_assignee_on_retry` (повтор и
   пометка прочитанным не создают новый вид, доставка одна).

4. **`tasks.create` fallback.** `if not suppress_notification:` и `if fallback:`
   → уведомление владельцу только при включённом потоке и резерве
   (`services/tasks.py:176–183`); `flow_fallback` — атрибут результата, не поле
   БД (`services/tasks.py:162`). Откат создания откатывает и уведомление
   (обе записи в одной транзакции). Подтверждено
   `test_manual_rollback_leaves_no_notification`.

5. **`template_runs` fallback.** `_create` идёт с `suppress_notification=True`;
   после успешного savepoint `transaction.on_commit` ставит `assigned` и (при
   `task.flow_fallback`) `flow_no_assignee` (`template_runs.py:208–214`); при
   откате внешней транзакции callback отбрасывается. Второго вида нет,
   исполнитель шаблона при включённом потоке не проверяется. Подтверждено
   `test_template_notifies_only_after_successful_savepoint` (fail ∈ {False, True}).

6. **Каталог и настройки.** `test_notify_catalog.py` TABLE дополнена строкой
   `flow_no_assignee` (order 218), счётчик модуля «Задачи» 8→9;
   `test_notify_catalog_2.py` и `test_notify_prefs.py` — аддитивные тесты строки
   и сохранения почтовой галочки; `test_messenger_notify_2.py` MODULE_COUNTS
   «Задачи» 8→9 и общий счётчик 56→57; `test_tasks_notify.py` — девять видов,
   `range(210, 219)`. Жёсткий счётчик прежнего среза
   `test_messenger_deploy.py` тоже обновлён 56→57 (см. R22-1). Пользователь без
   `tasks.use` вида не получает (`test_external_text_has_no_task_title`).

7. **Блокер исполнителя (дрейф instructions).** `git diff -- apps/instructions`
   пуст; `makemigrations instructions --check` показывает дрейф
   `0003_alter_instructionreminder_stage` (в миграции `0001` поле `stage` без
   `choices`, в модели — с `choices`). Модель последний раз менялась в срезе 010
   (`8f1de6e`), т.е. дрейф существовал до 022 и срезом не вызван. `makemigrations
   groups tasks --check --dry-run` → «No changes detected in apps 'groups',
   'tasks'». Исправление вне среза не требуется (решение владельца: `0003` для
   instructions не создавать).

8. **Границы.** Изменены 11 отслеживаемых файлов + новый
   `test_task_flow_notifications.py`; `docs/`, `specs/` не тронуты; подписанные
   SPEC-022/PLAN-022/TASKS-022 и CONST не изменены.

## Находки

### R22-1 — закрыта (в версии 1 — важно)

- **Факт (v1).** `test_messenger_deploy.py::test_slice_numbers_nineteen_points_forty_kinds_eight_purposes_and_order_61`
  жёстко проверял `len(catalog) == 56`, тогда как новый вид
  `tasks.flow_no_assignee` довёл каталог до 57; тест падал.
- **Исправление автора.** `backend/tests/test_messenger_deploy.py:486` —
  `assert len(catalog) == 57`.
- **Доказательство закрытия.** Независимый прогон
  `tests/test_messenger_deploy.py -q` → **14 passed in 44.86s**; основная
  выборка 5a перезапущена → **93 passed in 88.16s**.
- **Статус.** Закрыта; новых находок нет.

## Проверки инструментами

- Точечная проверка R22-1 (независимый прогон под `crm-work/slice020/test.lock`):
  `tests/test_messenger_deploy.py -q` → **14 passed in 44.86s**.
- Основная выборка этапа 5a (независимый прогон под той же блокировкой):
  `test_task_flow_notifications.py test_notify_catalog.py test_notify_catalog_2.py
  test_notify_prefs.py test_messenger_notify_2.py test_tasks_notify.py -q`
  → **93 passed in 88.16s**.
- Регрессия (независимый прогон под той же блокировкой):
  `test_task_flow_service.py test_task_flow_templates.py -q`
  → **45 passed in 72.63s**.
- Миграции: `makemigrations groups tasks --check --dry-run`
  → **No changes detected in apps 'groups', 'tasks'**.
- Диагностика блокера: `makemigrations instructions --check --dry-run`
  → `Migrations for 'instructions': 0003_alter_instructionreminder_stage`
  (дрейф `choices` на `InstructionReminder.stage`, вне среза).
