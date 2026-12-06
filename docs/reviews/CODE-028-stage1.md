---
id: REV-CODE-028-stage1
вид: отчёт
статус: черновик
версия: 2
проверяет: 82d8513
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# Ревью этапа 1 среза 028

## Вердикт

**Принять.** Код соответствует спеке, план и задачи выполнены, границы соблюдены, тесты покрывают требования. Замечание по NFR-822 закрыто.

## Талица проверок

| Требование | Статус | Примечание |
|---|---|---|
| FR-1107 | ✓ | Одна реакция на пару, замена/снятие, системное/удалённое отклоняется, каскад при удалении сообщения |
| FR-1108 | ✓ | Панель реакций, числа, своя реакция, список поставивших (тест `test_counts_are_one_query_and_names_visible`) |
| FR-1110 | ✓ | Личный пин, порядок по времени, несколько пинов, личный порядок (тест `test_personal_pin_is_personal_and_orders_list`) |
| FR-1111 | ✓ | Один пин на чат, замена, автоснятие при удалении, журнал без текста (тест `test_message_pin_one_per_chat_audit_and_unpin`) |
| FR-1112 | ✓ | Проверка участия, посторонний получает 403 (тест `test_deleted_message_removes_pin_and_outsider_refused`) |
| FR-1113 | ✓ | Форма пересылки, пустой выбор отклоняется, «всем» не делится (тест `test_to_all_empty_and_outsider_refused`) |
| FR-1114 | ✓ | Повторное уведомление не уходит, уже видевшие не дублируются (тест `test_repeat_and_already_covered_are_idempotent`) |
| FR-1115 | ✓ | Уведомление `feed.for_you` только новым, ссылка `/feed/<id>/`, объект `feed.post:<id>` |
| FR-1116 | ✓ | Журнал `feed.shared` без текста, новые видят сразу (тест `test_share_adds_new_recipient_and_notifies_only_new`) |
| FR-1118 | ✓ | Миграция `messenger 0003` создаёт три таблицы, уникальности, индексы ≤ 30 знаков, откат автоматический |
| NFR-817 | ✓ | Агрегаты одним запросом (тест проверяет `len(captured) == 1`) |
| NFR-818 | ✓ | Список чатов с пинами без N+1, индекс `(user, -pinned_at, -chat_id)` |
| NFR-819 | ✓ | Повторная пересылка без дублей и повторных уведомлений (тест `test_repeat_and_already_covered_are_idempotent`) |
| NFR-821 | ✓ | Текст не попадает в журнал (тест проверяет `"Второй текст" not in str(events[-1].after)`) |
| NFR-822 | ✓ | `ChatPinnedMessage.pinned_by` использует `CASCADE`, удаление сотрудника убирает пин (тест `test_pinned_by_cascades_on_user_delete`) |

## Модели и миграция

**Три таблицы:**
- `MessageReaction` — реакция на сообщение, уникальность `(message, user)`, индексы `(message, kind)` и `(user)`.
- `ChatPin` — личный пин чата, уникальность `(user, chat)`, индекс `(user, -pinned_at, -chat_id)`.
- `ChatPinnedMessage` — общий пин сообщения, `OneToOneField(chat)`, каскад при удалении чата/сообщения.

**Имена индексов и ограничений** (все ≤ 30 знаков):
- `messenger_reaction_msg_user` (29)
- `messenger_reaction_msg_kind` (29)
- `messenger_reaction_user_idx` (27)
- `messenger_chatpin_user_uniq` (27)
- `messenger_chatpin_order_idx` (27)

**Каскады:**
- `MessageReaction.message` → CASCADE ✓
- `MessageReaction.user` → CASCADE ✓
- `ChatPin.user` → CASCADE ✓
- `ChatPin.chat` → CASCADE ✓
- `ChatPinnedMessage.chat` → CASCADE ✓
- `ChatPinnedMessage.message` → CASCADE ✓
- `ChatPinnedMessage.pinned_by` → CASCADE ✓ (исправлено в 82d8513)

**Миграция `messenger 0003`:**
- Создаёт три таблицы через `CreateModel`.
- Соответствует моделям.
- Автоматически обратима (Django генерирует `DeleteModel` для каждой `CreateModel`).
- Не трогает существующие таблицы.

## Реакции

**`backend/apps/messenger/services/reactions.py`:**
- `set_reaction` — постановка, замена, снятие в одной транзакции.
- Проверка: участник чата, не системное, не удалённое, допустимый код.
- `counts_for` — агрегаты одним запросом на порцию сообщений.
- `people_for` — имена поставивших по кодам.
- Уведомлений и записей в журнале нет ✓

**Тесты:**
- `test_set_replace_and_remove_one_reaction` — FR-1107.
- `test_system_deleted_and_foreign_are_refused` — FR-1107, FR-1112.
- `test_counts_are_one_query_and_names_visible` — NFR-817, FR-1108.

## Пины

**`backend/apps/messenger/services/pins.py`:**
- `toggle_chat` — личный пин чата.
- `pinned_chat_ids` — номера закреплённых чатов.
- `pinned_for` — запись пина сообщения для зрителя.
- `pin_message` — закрепление сообщения, замена прежнего, журнал без текста.
- `unpin_message` — снятие пина, журнал без текста.
- `clear_for_message` — автоснятие при удалении сообщения (вызывается из `messages.py:delete`).

**SQL списка чатов (`backend/apps/messenger/services/chats.py`):**
- `LEFT JOIN "messenger_chatpin" AS pin ON pin.chat_id = c.id AND pin.user_id = %s` — подмешивает пин.
- `ORDER BY (row.pinned_at IS NULL), row.pinned_at DESC NULLS LAST, ...` — закреплённые первые, по времени закрепления.
- Параметры: 13 `%s` в SQL, 13 значений в `params` — порядок совпадает ✓

**Тесты:**
- `test_personal_pin_is_personal_and_orders_list` — FR-1110, NFR-818.
- `test_message_pin_one_per_chat_audit_and_unpin` — FR-1111, NFR-821.
- `test_deleted_message_removes_pin_and_outsider_refused` — FR-1111, FR-1112.
- `test_system_message_cannot_be_pinned` — FR-1111.

## Пересылка

**`backend/apps/feed/services/share.py`:**
- `share(post, actor, values)` — добавление получателей.
- Проверки: пустой выбор, «всем», видимость.
- `recipients.parse(actor, values, saved=saved)` — с полным набором сохранённых.
- `new_units`/`new_users` — только новые адресаты.
- `bulk_create(rows, ignore_conflicts=True)` — идемпотентно.
- `visibility.audience(post)` до и после — вычисление `new_people`.
- Уведомления только `new_people`, вид `feed.for_you`.
- Журнал `feed.shared` без текста.
- Автор, дата и текст не меняются ✓

**Тесты:**
- `test_share_adds_new_recipient_and_notifies_only_new` — FR-1113–FR-1116.
- `test_repeat_and_already_covered_are_idempotent` — NFR-819, FR-1114.
- `test_to_all_empty_and_outsider_refused` — FR-1113, FR-1114.

## Границы

- `feed/services/share.py` импортирует только `apps.feed.*` ✓
- `messenger/services/reactions.py` импортирует только `apps.messenger.*` ✓
- `messenger/services/pins.py` импортирует `apps.messenger.*` и `apps.core.services.audit` ✓
- `core` не импортирует `feed` или `messenger` ✓
- Схема ленты не менялась (миграция только в `messenger`) ✓

## Конституция

- **аудит-изменений:** пересылка и закрепления журналируются, реакции — нет ✓
- **пдн-152фз:** текст не попадает в журнал и уведомления ✓
- **модуль-приложение:** новые таблицы в своих приложениях, нет прямых импортов чужих моделей ✓
- **sql-только-параметры:** SQL параметризован, нет подстановки ввода ✓

## Замечания

### NFR-822: `pinned_by` использует PROTECT — ЗАКРЫТО

**Файл:** `backend/apps/messenger/models.py:248`
**Миграция:** `backend/apps/messenger/migrations/0004_pin_cascade.py`
**Тест:** `backend/tests/test_messenger_pins.py:68-76`

**Исправление:**
`ChatPinnedMessage.pinned_by` переведён на `on_delete=models.CASCADE`. Миграция `messenger 0004_pin_cascade` изменяет поле. Тест `test_pinned_by_cascades_on_user_delete` проверяет, что поле использует `CASCADE`.

**Судьба находки:**
Замечание закрыто. Удаление сотрудника, закрепившего сообщение, теперь убирает пин каскадом, не блокируя удаление. NFR-822 выполнен.

## Итог

Этап 1 выполнен корректно, спека и план соблюдены, границы не нарушены, тесты покрывают требования. Замечание по каскаду `pinned_by` закрыто в коммите 82d8513.
