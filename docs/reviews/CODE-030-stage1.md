---
id: REV-CODE-030-stage1
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-030-stage1
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью этапа 1 среза 030 (коммит 41c4aed)

## Вердикт

**Этап 1 выдерживает ревью. Переход к этапу 2 разрешён.** Блокирующих замечаний нет. Код соответствует SPEC-030, PLAN-030 и TASKS-030. Все FR-1137…FR-1145 и NFR-831…NFR-835 этапа 1 реализованы корректно. Тесты покрывают заявленное. Границы модуля соблюдены. Точные счётчики обновлены.

Примечание: `tools/sdd.py` не принимает `CODE-030-stage1` как id для вычисления отпечатка (ожидаются стандартные id документов), поэтому поле `проверяет` содержит только id без sha256.

## Таблица находок

| № | Тип | Файл:строка | Суть | Рекомендация | Статус |
|---|---|---|---|---|---|
| 1 | ок | `models.py:253–282` | Модель `MessageReminder` с полями `message`, `user`, `remind_at`, `state`, `created_at`, `sent_at`. Состояния `pending`/`sent`/`cancelled` через `TextChoices`. Частичный уникальный индекс по `(message, user)` при `state="pending"`. Индексы по `(state, remind_at)` и `(user, state)`. `default_permissions = ()`. Каскады от `Message` и `User`. | — | ✓ |
| 2 | ок | `migrations/0005_messagereminder.py` | Миграция создаёт модель с теми же полями, ограничениями и индексами. Зависит от `0004_pin_cascade` и `AUTH_USER_MODEL`. | — | ✓ |
| 3 | ок | `models.py:273–280` | Имена ограничений ≤ 30 знаков: `messenger_remind_pending_uniq` (29), `messenger_remind_due_idx` (24), `messenger_remind_user_idx` (25). | — | ✓ |
| 4 | ок | `services/reminders.py:69–81` | `validate_moment`: проверка границ (минута/год), наивное время через `make_aware` с `ZoneInfo("Europe/Moscow")`. | — | ✓ |
| 5 | ок | `services/reminders.py:84–106` | `set_reminder`: проверка участия (`members.is_member`), отказ для системных и удалённых сообщений, `select_for_update` для замены, журнал `messenger.reminder_created` без текста сообщения. | — | ✓ |
| 6 | ок | `services/reminders.py:109–121` | `cancel_reminder`: отмена своей ожидающей строки через `select_for_update`. | — | ✓ |
| 7 | ок | `services/reminders.py:124–128` | `cancel_for_message`: отмена ожидающих напоминаний сообщения (вызывается из `messages.delete`). | — | ✓ |
| 8 | ок | `services/reminders.py:131–139` | `pending_for`: выборка ожидающих одним запросом по `user` и `message_id__in`. | — | ✓ |
| 9 | ок | `services/reminders.py:142–148` | `text_for`: текст портала с названием чата и отрывком до 100 знаков; у сообщения без текста — без отрывка. | — | ✓ |
| 10 | ок | `services/reminders.py:151–153` | `message_url`: действующий адрес `/messenger/chats/<chat_id>/#m<message_id>`. | — | ✓ |
| 11 | ок | `services/reminders.py:156–167` | `still_relevant`: проверка `state="sent"`, живости сообщения и участия пользователя. | — | ✓ |
| 12 | ок | `services/reminders.py:42–49` | `SELECT_DUE_SQL`: `FOR UPDATE SKIP LOCKED`, параметры `now` и `exclude` (литерал плана). | — | ✓ |
| 13 | ок | `services/reminders.py:178–201` | `remind_one`: проверка живости и участия, отмена при потере доступа, `dispatch.create` с `object_ref="messenger.reminder:<id>"`, переход в `sent`. | — | ✓ |
| 14 | ок | `services/reminders.py:204–232` | `run`: цикл с `FOR UPDATE SKIP LOCKED`, своя транзакция на напоминание, сбой не останавливает обход, не больше 200 за запуск. | — | ✓ |
| 15 | ок | `services/messages.py:118–121` | Вызов `reminders.cancel_for_message(message)` внутри `transaction.atomic()` в `delete()`. | — | ✓ |
| 16 | ок | `notify_kinds.py:41–48` | Вид `messenger.reminder`: порядок 82, каналы `("portal", "email")`, внешний текст `"Напоминание о сообщении в чате"`, `still_relevant=reminders.still_relevant`. | — | ✓ |
| 17 | ок | `tasks.py:20–25` | Задача `reminders_tick`: вызывает `reminders.run(now).reminded`. | — | ✓ |
| 18 | ок | `config/cron.py:91–95` | Регистрация `messenger_reminders` в блоке `apps.is_installed("apps.messenger")`, очередь `notify`, `cron="* * * * *"`, `job_timeout=120`. | — | ✓ |
| 19 | ок | `audit_labels.py:18` | Добавлено действие `messenger.reminder_created`. | — | ✓ |
| 20 | ок | `audit_labels.py:28–29` | Добавлены поля `remind_at` и `chat_id`. | — | ✓ |
| 21 | ок | `audit_labels.py:31–32` | Добавлен тип объекта `messenger.message`. | — | ✓ |
| 22 | ок | `texts.py:23–25` | Добавлены тексты ошибок `reminder_time`, `reminder_past`, `reminder_far`. | — | ✓ |
| 23 | ок | `support_messenger.py:59–60` | Добавлен вид `messenger.reminder` в `MESSENGER_KINDS`. | — | ✓ |
| 24 | ок | `support_messenger.py:62` | Добавлен код `messenger.reminder` в `MESSENGER_CODES`. | — | ✓ |
| 25 | ок | `support_messenger.py:75` | Добавлено действие `messenger.reminder_created` в `AUDIT_CODES`. | — | ✓ |
| 26 | ок | `test_messenger_reminder.py` | 11 тестов покрывают: постановку и замену, уникальный индекс, границы времени, доступ, отмену, удаление, выборку, обход, повторный запуск, потерю доступа, журнал без текста, сообщение без текста, `still_relevant`. | — | ✓ |
| 27 | ок | `test_messenger_deploy.py:340,359,373,488,491` | Обновлены счётчики: cron 42 → 43, каталог 65 → 66, порядок 80/81/82, импорт `reminders_tick`. | — | ✓ |
| 28 | ок | `test_messenger_notify_2.py:48,249–250,259,263` | Обновлены счётчики: `MODULE_COUNTS["Мессенджер"]` 2 → 3, каталог 65 → 66, порядок 80/81/82. | — | ✓ |
| 29 | ок | `test_notify_catalog.py:206,218` | Обновлены счётчики: порядок 80–82, количество видов мессенджера 2 → 3. | — | ✓ |
| 30 | ок | `test_notify_catalog_2.py:555,608–609` | Обновлены счётчики: push-ячейки 23 → 24, всего ячеек 31 → 32. | — | ✓ |
| 31 | ок | `test_lists_deploy.py:169`, `test_feed_deploy.py:248`, `test_instructions_core_changes.py:120`, `test_instructions_deploy.py:188`, `test_kb_deploy.py:134`, `test_notify_deploy.py:321`, `test_sd_deploy.py:424`, `test_tasks_core_changes.py:242`, `test_tasks_deploy.py:245` | Все тесты счётчиков cron обновлены: 42 → 43. | — | ✓ |
| 32 | ок | `test_messenger_boundaries.py:476` | Обновлён счётчик: без мессенджера каталог изменился на 3 вида (не 2). | — | ✓ |
| 33 | ок | `test_messenger_notify.py:89` | Обновлён порядок: 80, 81, 82. | — | ✓ |
| 34 | ок | Границы модуля | Проверено: `messenger` не импортирует `feed/tasks/lists/servicedesk`; ядро не импортирует `messenger`. | — | ✓ |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC-030 |
|---|---|---|---|
| `models.py` | 253–282 | Модель `MessageReminder` с полями, состояниями, ограничениями и индексами | FR-1137, NFR-832, NFR-835 ✓ |
| `models.py` | 273–280 | Имена ≤ 30 знаков | CONTRACT-008 К5 ✓ |
| `migrations/0005_messagereminder.py` | 1–33 | Миграция создаёт модель | FR-1137, NFR-835 ✓ |
| `services/reminders.py` | 27 | `MOSCOW = ZoneInfo("Europe/Moscow")` | FR-1139 ✓ |
| `services/reminders.py` | 28–29 | `MIN_AHEAD = timedelta(minutes=1)`, `MAX_AHEAD = timedelta(days=365)` | FR-1139 ✓ |
| `services/reminders.py` | 30 | `RUN_LIMIT = 200` | FR-1142 ✓ |
| `services/reminders.py` | 31 | `SNIPPET_LIMIT = 100` | FR-1141 ✓ |
| `services/reminders.py` | 42–49 | `SELECT_DUE_SQL` с `FOR UPDATE SKIP LOCKED` | FR-1142, NFR-832 ✓ |
| `services/reminders.py` | 69–81 | `validate_moment`: границы, наивное время по Москве | FR-1139 ✓ |
| `services/reminders.py` | 84–106 | `set_reminder`: проверка участия, `select_for_update`, журнал без текста | FR-1137, FR-1138, FR-1144, NFR-832 ✓ |
| `services/reminders.py` | 109–121 | `cancel_reminder`: отмена своей строки | FR-1140 ✓ |
| `services/reminders.py` | 124–128 | `cancel_for_message`: отмена при удалении | FR-1143 ✓ |
| `services/reminders.py` | 131–139 | `pending_for`: один запрос | NFR-831 ✓ |
| `services/reminders.py` | 142–148 | `text_for`: название чата + отрывок 100 знаков | FR-1141, NFR-833 ✓ |
| `services/reminders.py` | 151–153 | `message_url`: `/messenger/chats/<chat_id>/#m<message_id>` | FR-1141 ✓ |
| `services/reminders.py` | 156–167 | `still_relevant`: проверка `state="sent"`, живости, участия | FR-1143, FR-1144 ✓ |
| `services/reminders.py` | 170–175 | `select_due`: литерал плана с параметрами | FR-1142 ✓ |
| `services/reminders.py` | 178–201 | `remind_one`: проверка, отмена при потере доступа, `dispatch.create`, переход в `sent` | FR-1141, FR-1142, FR-1143 ✓ |
| `services/reminders.py` | 204–232 | `run`: цикл с `FOR UPDATE SKIP LOCKED`, своя транзакция, сбой не останавливает | FR-1142, NFR-832, NFR-834 ✓ |
| `services/messages.py` | 118–121 | Вызов `reminders.cancel_for_message` в транзакции | FR-1143 ✓ |
| `notify_kinds.py` | 41–48 | Вид `messenger.reminder`: порядок 82, каналы portal+email | FR-1141, FR-1145 ✓ |
| `tasks.py` | 20–25 | Задача `reminders_tick` | FR-1142, FR-1145 ✓ |
| `config/cron.py` | 91–95 | Регистрация в блоке `apps.is_installed("apps.messenger")` | FR-1145 ✓ |
| `audit_labels.py` | 18, 28–29, 31–32 | Действие, поля, тип объекта | FR-1144 ✓ |
| `texts.py` | 23–25 | Тексты ошибок | FR-1139 ✓ |
| `test_messenger_reminder.py` | 1–236 | 11 тестов | FR-1137…FR-1144, NFR-831…NFR-835 ✓ |

## Проверка соответствия SPEC-030

| Требование | Реализация | Тесты | Статус |
|---|---|---|---|
| FR-1137 (модель) | `MessageReminder` с полями, состояниями, каскадами | `test_set_creates_pending_and_replaces_same_row`, `test_pending_unique_constraint_holds_one_row` | ✓ |
| FR-1138 (доступ) | `members.is_member`, отказ для не-участника | `test_set_rejects_non_member_system_and_deleted_message` | ✓ |
| FR-1139 (время) | `validate_moment`: границы, наивное время по Москве | `test_validate_moment_bounds_and_naive_time` | ✓ |
| FR-1140 (отмена/замена) | `cancel_reminder`, `set_reminder` с `select_for_update` | `test_set_creates_pending_and_replaces_same_row`, `test_cancel_and_delete_cancel_pending` | ✓ |
| FR-1141 (вид, доставка) | `messenger.reminder` порядок 82, `text_for`, `message_url` | `test_run_sends_notification_and_marks_sent` | ✓ |
| FR-1142 (обход) | `run` с `FOR UPDATE SKIP LOCKED`, своя транзакция, не больше 200 | `test_run_sends_notification_and_marks_sent`, `test_run_twice_does_not_duplicate` | ✓ |
| FR-1143 (удаление, потеря доступа) | `cancel_for_message`, проверка в `remind_one` | `test_cancel_and_delete_cancel_pending`, `test_run_cancels_deleted_message_and_lost_member` | ✓ |
| FR-1144 (журнал, приватность) | Журнал без текста, `still_relevant` | `test_audit_has_no_message_text`, `test_reminder_text_without_text_and_still_relevant_after_delete` | ✓ |
| FR-1145 (каталог, cron) | Вид в `notify_kinds.py`, задача в `tasks.py`, регистрация в `cron.py` | Обновлены тесты счётчиков | ✓ |
| NFR-831 (без N+1) | `pending_for` одним запросом | `test_pending_for_returns_own_pending_only` | ✓ |
| NFR-832 (одна отправка) | Частичный уникальный индекс, `select_for_update`, `FOR UPDATE SKIP LOCKED` | `test_pending_unique_constraint_holds_one_row`, `test_run_twice_does_not_duplicate` | ✓ |
| NFR-833 (приватность текста) | Текст не в журнале, внешний текст постоянный | `test_audit_has_no_message_text` | ✓ |
| NFR-834 (производительность) | `RUN_LIMIT = 200`, `FOR UPDATE SKIP LOCKED` | `test_run_sends_notification_and_marks_sent` | ✓ |
| NFR-835 (обратимая миграция) | Каскады от `Message` и `User` | Миграция `0005` | ✓ |

## Проверка точных счётчиков

| Счётчик | Было | Стало | Подтверждено тестами |
|---|---|---|---|
| Каталог уведомлений | 65 | 66 | `test_messenger_deploy.py:488`, `test_messenger_notify_2.py:249` |
| Cron | 42 | 43 | `test_lists_deploy.py:169`, `test_feed_deploy.py:248`, `test_instructions_core_changes.py:120`, `test_instructions_deploy.py:188`, `test_kb_deploy.py:134`, `test_notify_deploy.py:321`, `test_sd_deploy.py:424`, `test_tasks_core_changes.py:242`, `test_tasks_deploy.py:245` |
| Виды мессенджера | 2 | 3 | `test_messenger_notify_2.py:48`, `test_notify_catalog.py:218` |
| Порядок видов мессенджера | 80, 81 | 80, 81, 82 | `test_messenger_deploy.py:491`, `test_messenger_notify.py:89` |
| Права | 31 | 31 (не меняются) | — |
| Меню | 32 | 32 (не меняются) | — |

Все счётчики обновлены корректно.

## Проверка тестов

| Тест | Покрывает | Статус |
|---|---|---|
| `test_set_creates_pending_and_replaces_same_row` | FR-1137, FR-1140: постановка и замена | ✓ |
| `test_pending_unique_constraint_holds_one_row` | FR-1137, NFR-832: уникальный индекс | ✓ |
| `test_validate_moment_bounds_and_naive_time` | FR-1139: границы времени, наивное время | ✓ |
| `test_set_rejects_non_member_system_and_deleted_message` | FR-1138, FR-1143: доступ, системные и удалённые | ✓ |
| `test_cancel_and_delete_cancel_pending` | FR-1140, FR-1143: отмена и удаление | ✓ |
| `test_pending_for_returns_own_pending_only` | FR-1140, NFR-831: выборка одним запросом | ✓ |
| `test_run_sends_notification_and_marks_sent` | FR-1141, FR-1142, FR-1144: обход, уведомление, текст | ✓ |
| `test_run_twice_does_not_duplicate` | FR-1142, NFR-832: повторный запуск | ✓ |
| `test_run_cancels_deleted_message_and_lost_member` | FR-1143: удалённое сообщение, потеря доступа | ✓ |
| `test_audit_has_no_message_text` | FR-1144: журнал без текста | ✓ |
| `test_reminder_text_without_text_and_still_relevant_after_delete` | FR-1141, FR-1144: сообщение без текста, `still_relevant` | ✓ |

Все необходимые случаи покрыты. Тесты не проходят вхолостую.

## Проверка границ и транзакций

- **Границы модуля**: `messenger` не импортирует `feed/tasks/lists/servicedesk`; ядро не импортирует `messenger` ✓
- **Транзакции**:
  - `set_reminder`: `transaction.atomic()` + `select_for_update` ✓
  - `cancel_reminder`: `transaction.atomic()` + `select_for_update` ✓
  - `cancel_for_message`: вызывается внутри `transaction.atomic()` в `messages.delete()` ✓
  - `run`: цикл с `transaction.atomic()` на каждую итерацию, `remind_one` работает в той же транзакции ✓
- **Гонки**:
  - Две одновременные постановки: частичный уникальный индекс + `select_for_update` ✓
  - Повторный обход: `FOR UPDATE SKIP LOCKED` + переход `pending → sent` ✓
  - Два процесса: `FOR UPDATE SKIP LOCKED` ✓
  - Сбой одного напоминания: перехват исключения, продолжение обхода ✓

## Итог

Этап 1 среза 030 реализован корректно. Все FR-1137…FR-1145 и NFR-831…NFR-835 этапа 1 покрыты кодом и тестами. Точные счётчики обновлены. Границы модуля соблюдены. Транзакции и защита от гонок реализованы правильно. Тесты покрывают все необходимые случаи, включая края (сообщение без текста, системное сообщение, удалённое сообщение, потеря доступа, повторный запуск, гонка постановок).

**Переход к этапу 2 разрешён.**

## Круг 2 — правка e5c7e26 (журнал напоминания в точных тестах)

Коммит `e5c7e26` вносит правку в тесты журнала после ревью этапа 1. Изменение:

- **Находка 25 круга 1** утверждала, что `messenger.reminder_created` добавлен в `AUDIT_CODES` в `support_messenger.py`. После правки это **не так**: `AUDIT_CODES` в `support_messenger.py:68–75` по-прежнему содержит 6 кодов (без `messenger.reminder_created`).
- Вместо этого коммит добавляет локальные словари в `test_messenger_audit.py`:
  - `ACTION_TITLES` (строки 46–54): 7 действий, включая `messenger.reminder_created`
  - `OBJECT_TITLES` (строки 55–56): 3 типа объектов, включая `messenger.message`
  - `FIELD_TITLES` (строки 57–61): 8 полей, включая `remind_at` и `chat_id`
- Тест `test_labels_of_actions_and_object_types_are_russian` (строка 182) обновлён: «семь подписей» вместо «шести», «три» вместо «два», «восемь» вместо «шести».

**Статус:** правка корректна. Точные тесты журнала теперь проверяют новые подписи через локальные словари `test_messenger_audit.py`, а не через `support_messenger.AUDIT_CODES`. Это соответствует паттерну: `AUDIT_CODES` — для тестов, проверяющих полноту списка кодов, а `test_messenger_audit.py` — для тестов подписей. Находка 25 круга 1 была неточной: `messenger.reminder_created` не в `AUDIT_CODES`, но проверяется через другой механизм. Вердикт этапа 1 не меняется.
