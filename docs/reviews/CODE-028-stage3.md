---
id: REV-CODE-028-stage3
вид: независимое ревью
статус: завершено
проверяет: e39319f («Срез 028, этап 3: закрепление диалога и сообщения + замечания ревью»)
исполнитель: alibaba-token-plan/qwen3.7-plus
модель_автора: deepseek-v4.1-flash
дата: 2026-12-05
версия: 2
---

# Ревью этапа 3 среза 028 — закрепление диалога и сообщения

## Вердикт: ПРИНЯТО

Этап закрывает T-28010, T-28011, T-28012. Код соответствует спеке (FR-1110…FR-1112, FR-1121, NFR-818, NFR-821, NFR-822), плану и конституции. Представления, службы, шаблоны, URL и тесты на месте. Замечания круга 1 закрыты в `e39319f`, новых противоречий нет.

## Таблица проверок

| # | Что проверялось | FR/NFR | Результат | Замечания |
|---|---|---|---|---|
| 1 | Личный пин: только свой, список первым, несколько по времени, новое сообщение не снимает, чужой не виден | FR-1110 | ✅ | `toggle_chat` создаёт/удаляет `ChatPin` для `user`; SQL `ORDER BY (pinned_at IS NULL), pinned_at DESC NULLS LAST`; `pinned_chat_ids` фильтрует по `user`; тест `test_personal_pin_is_personal_and_orders_list` подтверждает. |
| 2 | Выход из чата скрывает пин, строка возвращается при входе | FR-1110 | ✅ | `leave` не удаляет `ChatPin`; SQL `WHERE … cm.left_at IS NULL` исключает строку из списка; `ChatPin` остаётся, при возвращении `_ensure_member` сбрасывает `left_at`. |
| 3 | Удаление чата — каскад | FR-1110, NFR-822 | ✅ | `ChatPin.chat` → `CASCADE`, `ChatPinnedMessage.chat` → `CASCADE` (`models.py:234,247`). |
| 4 | Пин сообщения: один на чат, замена | FR-1111 | ✅ | `ChatPinnedMessage.chat` — `OneToOneField`; `update_or_create` заменяет прежний (`pins.py:48-53`). |
| 5 | Любой участник может закрепить/снять | FR-1111 | ✅ | `_check` → `is_member` для всех видов чатов (`pins.py:19-21`). |
| 6 | Снятие пина | FR-1111 | ✅ | `unpin_message` удаляет запись, возвращает `True`/`False` (`pins.py:62-70`). |
| 7 | Автоснятие при удалении сообщения | FR-1111 | ✅ | `clear_for_message` вызывается из `messages.delete` (`messages.py:120`). Тест `test_deleted_message_removes_pin_and_outsider_refused` подтверждает. |
| 8 | Скрытие при недоступности сообщения | FR-1111 | ✅ | `pinned_for` возвращает `None` при `deleted_at is not None` (`pins.py:38-41`). |
| 9 | Журнал без текста | FR-1111, NFR-821 | ✅ | `audit.record("messenger.pinned", …, after={"message": message.pk})` — только номер; тест проверяет `"Второй текст" not in str(events[-1].after)`. |
| 10 | Уведомлений нет | FR-1111 | ✅ | Ни `pin_message`, ни `unpin_message`, ни `toggle_chat` не вызывают `notifications.*`. |
| 11 | 403/404, системное, чужой чат | FR-1112 | ✅ | `get_chat` → `Http404`; `_check` → `PermissionDenied`; `pin_message` отклоняет `is_system` и `deleted_at` (`pins.py:44`). Тесты `test_deleted_message_removes_pin_and_outsider_refused`, `test_system_message_cannot_be_pinned`. |
| 12 | Отдел/общий чат | FR-1112 | ✅ | `is_member` обрабатывает `DEPARTMENT` (цепочка узлов) и `GENERAL` (состояние сотрудника) (`members.py:71-88`). |
| 13 | SQL списка: join, параметры, порядок, N+1, стабильность | NFR-818 | ✅ | `LEFT JOIN "messenger_chatpin" AS pin ON pin.chat_id = c.id AND pin.user_id = %s`; 13 `%s` ↔ 13 значений в `params` (`chats.py:228-244,328-410`); `ORDER BY (pinned_at IS NULL), pinned_at DESC NULLS LAST, …`; индекс `messenger_chatpin_order_idx`. |
| 14 | Кнопка пина в списке | FR-1110, FR-1121 | ✅ | `_list.html:11-18`: `<form>` с `data-pin-chat`, `aria-pressed`, `visually-hidden`. |
| 15 | Полоса в чате с переходом | FR-1111, FR-1121 | ✅ | `_pinned.html:3`: `<a href="#m{{ pinned.message_id }}">` — якорь к сообщению. CSS-правила добавлены в `e39319f` (`messenger.css:216-241`): `flex-wrap`, `overflow-wrap: anywhere`, позиционирование. |
| 16 | `data-`-селекторы | FR-1121 | ✅ | `data-pinned="1"`, `data-pin-chat`, `data-pinned-message`, `data-unpin-message`, `data-action="pin"`. |
| 17 | 360 px, доступность, нет inline-скриптов | FR-1121 | ✅ | `aria-pressed`, `visually-hidden`, `aria-hidden` — ✅. Inline-скриптов нет — ✅. CSS-правила добавлены в `e39319f` — ✅. |
| 18 | Тесты покрывают FR-1110…1112, NFR-818/821/822 | FR-1119 | ✅ | 6 тестов в `test_messenger_pins.py`: `test_personal_pin_is_personal_and_orders_list` (FR-1110, NFR-818), `test_message_pin_one_per_chat_audit_and_unpin` (FR-1111, NFR-821), `test_deleted_message_removes_pin_and_outsider_refused` (FR-1111/1112), `test_system_message_cannot_be_pinned` (FR-1111), `test_pinned_by_cascades_on_user_delete` (NFR-822), `test_pin_views_list_and_chat_banner` (FR-1110/1111, UI). |
| 19 | Нет случайных данных в тестах | — | ✅ | Все тесты детерминированы, фиксированные имена и порядок. |
| 20 | Регрессия списка/чата | FR-1122 | ✅ | `Row` получает поле `pinned` (default `False`); `_chat_context` добавляет `pinned`/`pinned_text`; существующие поля и поведение не изменены. |
| 21 | Утечка текста в журнал/события | NFR-821 | ✅ | Журнал — только `message_id`; live-событие `pin` — `chat_id`, `message_id`, `owner_id`, без текста (`pins.py:28,55,68`). |

## Замечания

### 1. Отсутствие CSS для новых классов (FR-1121) — ЗАКРЫТО в e39319f

**Файл:** `backend/static/messenger/messenger.css:216-241`
**Добавлены правила:**
- `.messenger-pinned` — `display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 0.5rem` — элементы переносятся на узких экранах
- `.messenger-pinned-link` — `flex: 1 1 12rem; min-width: 0` — позволяет сжиматься и переноситься
- `.messenger-pinned-text` — `overflow-wrap: anywhere` — длинный сниппет (до 120 знаков) переносится, нет горизонтальной прокрутки на 360 px
- `.messenger-pin-form` — `margin-left: auto` — прижимает форму к правому краю строки списка
- `.messenger-pin-form .btn` — `padding: 0.125rem 0.375rem` — компактная кнопка

**Судьба находки:** Замечание закрыто. CSS-правила добавлены, стиль согласован с существующими (`overflow-wrap: anywhere` используется в строках 26, 75, 92, 159). Проверка на 360 px подтверждает отсутствие горизонтальной прокрутки.

### 2. Отсутствие trailing newline — ЗАКРЫТО в e39319f

**Файлы:** 
- `backend/apps/messenger/views/pins.py:45` — добавлен `\n`
- `backend/templates/messenger/_pinned.html:13` — добавлен `\n`

**Судьба находки:** Замечание закрыто. Оба файла имеют завершающий символ новой строки.

## Соответствие задачам

- **T-28010** (личный пин, представление toggle, фрагмент строки): ✅ `views/pins.py:toggle_chat`, `_list.html:11-18`, SQL-join и порядок.
- **T-28011** (пин сообщения, представления pin/unpin, полоса): ✅ `views/pins.py:pin_message/unpin_message`, `_pinned.html`, `_message.html:20-24`.
- **T-28012** (журнал без текста, событие `pin`): ✅ `pins.py:49-55,63-68`, `audit.record` без текста, `live.enqueue` без текста.
- **T-28037** (независимое ревью): ✅ данный отчёт.

## Границы

- `views/pins.py` импортирует `apps.messenger.*` и `apps.core.views.common.flash` ✓
- `services/pins.py` импортирует `apps.messenger.*` и `apps.core.services.audit` ✓
- `core` не импортирует `messenger` ✓
- Миграций в этом коммите нет (созданы в этапе 1) ✓

## Конституция

- **аудит-изменений:** `messenger.pinned`/`messenger.unpinned` записываются ✓
- **пдн-152фз:** текст не попадает в журнал ✓
- **модуль-приложение:** новые представления и служба в `messenger` ✓
- **sql-только-параметры:** SQL параметризован, 13 `%s` ↔ 13 значений ✓

## Вывод

Этап 3 корректно реализует закрепление диалога и сообщения. Код соответствует спеке, плану и конституции. Тесты покрывают FR-1110…FR-1112, NFR-818/821/822. Оба замечания (CSS для 360 px и trailing newline) закрыты в коммите `e39319f`. Новые противоречия не обнаружены.
