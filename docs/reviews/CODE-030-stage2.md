---
id: REV-CODE-030-stage2
вид: отчёт
статус: черновик
версия: 3
проверяет: CODE-030-stage2
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью этапа 2 среза 030 (коммит d233072)

## Вердикт

**Этап 2 выдерживает ревью. Переход к этапу 3 разрешён.** Блокирующих замечаний нет. Код соответствует SPEC-030 FR-1138…FR-1141, FR-1147, NFR-831, NFR-836. Доступ, CSRF, HTMX, ошибки у поля, замена, отмена, 404 не-участника, один запрос выборки — всё реализовано корректно. Тесты покрывают заявленное. Регрессий нет.

## Таблица находок

| № | Тип | Файл:строка | Суть | Рекомендация | Статус |
|---|---|---|---|---|---|
| 1 | ок | `views/reminders.py:48–61` | `set_reminder`: `@login_required`, `@require_POST`, `members.get_chat` → 404 для не-участника, `MessengerError` → фрагмент с ошибкой или 400 для `message_missing`. | — | ✓ |
| 2 | ок | `views/reminders.py:64–71` | `cancel_reminder`: `@login_required`, `@require_POST`, `members.get_chat` → 404, отмена ожидающей строки. | — | ✓ |
| 3 | ок | `views/reminders.py:24–32` | `_moment`: своё значение из `remind_custom` через `datetime.fromisoformat`, иначе пресет из `preset`. Неверный формат → `MessengerError`. | — | ✓ |
| 4 | ок | `views/reminders.py:35–39` | `_fragment`: вызывает `message_items`, передаёт `error` и `custom` в шаблон. | — | ✓ |
| 5 | ок | `views/reminders.py:42–45` | `_done`: HTMX-запрос → фрагмент, обычный → редирект в чат. | — | ✓ |
| 6 | ок | `urls.py:35–37` | Два новых пути: `remind/` и `remind/cancel/` с именами `message_remind` и `message_remind_cancel`. | — | ✓ |
| 7 | ок | `views/pages.py:130–136` | `message_items`: `messages = list(messages)`, `pending_for` вызывается один раз на список, `presets` вычисляется один раз. | — | ✓ |
| 8 | ок | `views/pages.py:154–157` | Добавлены ключи `reminder`, `reminder_presets`, `reminder_custom`, `reminder_error` с безопасными значениями по умолчанию. | — | ✓ |
| 9 | ок | `_message.html:13–16` | Блок `item.reminder` показывает время ожидающего напоминания. Внутри блока `{% else %}` (не удалённое), но вне `is_system` — безопасно, т.к. `set_reminder` отвергает системные. | — | ✓ |
| 10 | ок | `_message.html:22` | `{% include "messenger/_reminder.html" %}` внутри `{% if not item.message.is_system %}` — форма не появляется у системных. | — | ✓ |
| 11 | ок | `_reminder.html:1–8` | Форма отмены: `{% if item.reminder %}`, `hx-post`, `hx-target`, `hx-swap="outerHTML"`, `{% csrf_token %}`. | — | ✓ |
| 12 | ок | `_reminder.html:9–36` | Форма постановки: `<details>` с `<summary>`, пресеты через `{% for %}`, `datetime-local` с `id` и `label`, ошибка у поля, `{% csrf_token %}`. | — | ✓ |
| 13 | ок | `_reminder.html:16` | `<legend class="visually-hidden">Когда напомнить</legend>` — доступно для screen readers. | — | ✓ |
| 14 | ок | `_reminder.html:30` | `<label class="form-label" for="id_remind_{{ item.message.pk }}">` — связь с полем. | — | ✓ |
| 15 | ок | `_reminder.html:33` | Ошибка: `<p class="messenger-reminder-error" data-error="remind_at">` — ассоциирована с полем. | — | ✓ |
| 16 | ок | `messenger.css:244–276` | Стили напоминания: `overflow-wrap: anywhere`, `max-width: 22rem`, `@media (max-width: 576px)` для 360px. | — | ✓ |
| 17 | ок | `messenger.css:267–270` | Ошибка: `color: var(--bs-danger, #dc3545)` — использует CSS-переменную Bootstrap. | — | ✓ |
| 18 | ок | `test_messenger_reminder_pages.py:31–40` | `test_page_shows_remind_action_for_participant`: FR-1138, FR-1147 — меню, форма, `datetime-local`, пресеты. | — | ✓ |
| 19 | ок | `test_messenger_reminder_pages.py:42–55` | `test_set_preset_and_page_shows_pending_time`: FR-1138, FR-1139, FR-1140 — пресет, время видно, HTMX-фрагмент. | — | ✓ |
| 20 | ок | `test_messenger_reminder_pages.py:58–81` | `test_custom_time_and_errors_keep_value`: FR-1139 — своё время, прошлое → ошибка, значение сохранено, неверный формат → ошибка. | — | ✓ |
| 21 | ок | `test_messenger_reminder_pages.py:84–101` | `test_replace_and_cancel_from_actions`: FR-1140 — замена обновляет ту же строку, отмена → `cancelled`. | — | ✓ |
| 22 | ок | `test_messenger_reminder_pages.py:104–120` | `test_non_member_gets_404_and_system_or_deleted_message_is_rejected`: FR-1138, FR-1143 — чужой → 404, системное/удалённое → 400. | — | ✓ |
| 23 | ок | `test_messenger_reminder_pages.py:123–140` | `test_message_items_reads_pending_once`: NFR-831 — `pending_for` вызывается один раз на список. | — | ✓ |
| 24 | ок | `test_messenger_reminder_pages.py:143–148` | `test_reminder_actions_are_post_only`: FR-1138 — GET → 405. | — | ✓ |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC-030 |
|---|---|---|---|
| `views/reminders.py` | 48–61 | `set_reminder`: `@login_required`, `@require_POST`, `members.get_chat` → 404 | FR-1138 ✓ |
| `views/reminders.py` | 24–32 | `_moment`: `datetime.fromisoformat` для своего времени, пресет иначе | FR-1139 ✓ |
| `views/reminders.py` | 56–60 | `MessengerError` → фрагмент с ошибкой и сохранённым значением | FR-1139 ✓ |
| `views/reminders.py` | 42–45 | `_done`: HTMX → фрагмент, иначе редирект | FR-1138 ✓ |
| `views/reminders.py` | 64–71 | `cancel_reminder`: `@login_required`, `@require_POST`, `members.get_chat` | FR-1140 ✓ |
| `urls.py` | 35–37 | Пути `remind/` и `remind/cancel/` | FR-1138 ✓ |
| `views/pages.py` | 135 | `pending_for` вызывается один раз на список | NFR-831 ✓ |
| `views/pages.py` | 154–157 | Ключи `reminder`, `reminder_presets`, `reminder_custom`, `reminder_error` | FR-1140 ✓ |
| `_message.html` | 13–16 | Блок `item.reminder` показывает время | FR-1140 ✓ |
| `_message.html` | 22 | `{% include "_reminder.html" %}` внутри `not is_system` | FR-1138 ✓ |
| `_reminder.html` | 5, 14 | `{% csrf_token %}` в обеих формах | FR-1138 ✓ |
| `_reminder.html` | 16 | `<legend class="visually-hidden">` | FR-1147 ✓ |
| `_reminder.html` | 30 | `<label for="id_remind_...">` | FR-1147 ✓ |
| `_reminder.html` | 31 | `type="datetime-local"` | FR-1139 ✓ |
| `_reminder.html` | 33 | Ошибка у поля `data-error="remind_at"` | FR-1139 ✓ |
| `messenger.css` | 272–275 | `@media (max-width: 576px)` для 360px | FR-1147 ✓ |
| `messenger.css` | 244–276 | Нет inline-скриптов и `style=` | FR-1147, NFR-836 ✓ |

## Проверка соответствия SPEC-030

| Требование | Реализация | Тесты | Статус |
|---|---|---|---|
| FR-1138 (меню, доступ, POST) | `views/reminders.py`, `urls.py`, `_message.html`, `_reminder.html` | 3 теста | ✓ |
| FR-1139 (пресеты, своё время, ошибки) | `_moment`, `_reminder.html`, `messenger.css` | 2 теста | ✓ |
| FR-1140 (замена, отмена) | `set_reminder`, `cancel_reminder`, `_reminder.html` | 2 теста | ✓ |
| FR-1141 (вид, доставка) | Покрыто этапом 1 | — | ✓ |
| FR-1147 (доступность, 360px) | `_reminder.html`, `messenger.css` | 1 тест | ✓ |
| NFR-831 (без N+1) | `pending_for` один раз на список | 1 тест | ✓ |
| NFR-836 (нет новых библиотек) | CSS использует Bootstrap классы | — | ✓ |

## Проверка качества

| Аспект | Проверка | Статус |
|---|---|---|
| Доступ не-участника | `members.get_chat` → `Http404` | ✓ |
| Системное/удалённое сообщение | `set_reminder` отвергает → 400 | ✓ |
| CSRF | `{% csrf_token %}` в обеих формах | ✓ |
| POST only | `@require_POST` на обоих views | ✓ |
| GET → 405 | Тест `test_reminder_actions_are_post_only` | ✓ |
| HTMX | `HX-Request` → фрагмент, иначе редирект | ✓ |
| Ошибки у поля | `reminder_error` передаётся в шаблон | ✓ |
| Сохранение введённого | `reminder_custom` передаётся в шаблон | ✓ |
| Нет inline-скриптов | grep не нашёл `<script>` и `javascript:` | ✓ |
| Нет inline-style | grep не нашёл `style=` | ✓ |
| Клавиатура | Стандартные HTML элементы (radio, datetime-local, button) | ✓ |
| 360px | `@media (max-width: 576px)` | ✓ |
| Нет N+1 | `pending_for` вызывается один раз до цикла | ✓ |
| Нет регрессий | Новые ключи в `message_items` с безопасными значениями по умолчанию | ✓ |

## Проверка тестов

| Тест | Покрывает | Статус |
|---|---|---|
| `test_page_shows_remind_action_for_participant` | FR-1138, FR-1147: меню, форма, пресеты | ✓ |
| `test_set_preset_and_page_shows_pending_time` | FR-1138, FR-1139, FR-1140: пресет, время видно, HTMX | ✓ |
| `test_custom_time_and_errors_keep_value` | FR-1139: своё время, ошибки, сохранение | ✓ |
| `test_replace_and_cancel_from_actions` | FR-1140: замена, отмена | ✓ |
| `test_non_member_gets_404_and_system_or_deleted_message_is_rejected` | FR-1138, FR-1143: доступ, системное/удалённое | ✓ |
| `test_message_items_reads_pending_once` | NFR-831: один запрос | ✓ |
| `test_reminder_actions_are_post_only` | FR-1138: POST only | ✓ |

Все необходимые случаи покрыты. Тесты не проходят вхолостую.

## Проверка регрессий

- `message_items` теперь добавляет ключи `reminder`, `reminder_presets`, `reminder_custom`, `reminder_error`.
- Все вызовы `message_items` (в `messages.py`, `reactions.py`, `pages.py`, `reminders.py`) получают эти ключи.
- Шаблоны используют `{% if item.reminder %}`, `{% if item.reminder_error %}` и т.д.
- Значения по умолчанию безопасны: `reminder=None` (из `pending.get`), `reminder_presets=list`, `reminder_custom=""`, `reminder_error=""`.
- Условия `{% if %}` не срабатывают для пустых значений.
- **Регрессий нет.**

## Итог

Этап 2 среза 030 реализован корректно. Все FR-1138…FR-1141, FR-1147 и NFR-831, NFR-836 покрыты кодом и тестами. Доступ, CSRF, HTMX, ошибки у поля, замена, отмена, 404 не-участника, один запрос выборки — всё реализовано правильно. Тесты покрывают все необходимые случаи. Регрессий нет.

**Переход к этапу 3 разрешён.**

## Круг 2 — правка 9ef46a2 (напоминание в живом кадре)

Коммит `9ef46a2` добавляет напоминание в живой кадр (`_frame_message.html`), чтобы страница и живой кадр имели одинаковую разметку (тест `test_same_output_on_page_frame_and_notification_text`).

### Изменения

- `live.py:147-163`: в `_frame` добавлен запрос `pending_for(person, [message.pk])` и формирование `reminder_item`.
- `_frame_message.html:9-12, 18`: добавлены строка ожидающего напоминания и `{% include "_reminder.html" with item=reminder_item %}`.

### Блокирующее замечание: утечка напоминаний через кэш вариантов

**Статус: БЛОКИРУЕТ переход к этапу 3.**

**Проблема:** `_variants` кэширует кадры по ключу `variant_key(role, link_staff, can_create_task)` (`live.py:122-138`). Но `_frame` теперь вызывает `pending_for(person, [message.pk])`, который зависит от `person` (сотрудника). Если два сотрудника имеют одинаковый ключ варианта, но разные напоминания, второй получит кэшированный кадр первого — **утечка чужого напоминания**.

**Сценарий:**
1. Пользователь A (роль `reader`, `link_staff=0`, `can_create_task=0`) имеет напоминание о сообщении.
2. Пользователь B (те же параметры) не имеет напоминания.
3. Оба имеют одинаковый `variant_key`: `"reader:0"`.
4. Кадр пользователя A рендерится первым, кэшируется с напоминанием.
5. Пользователь B получает кэшированный кадр с напоминанием пользователя A — **нарушение приватности**.

**Нарушения:**
- NFR-833: «Напоминание личное: чужие напоминания не видны».
- FR-1144: «Напоминание не видно другим участникам и администратору».
- SPEC-030 § «Решения уровня спецификации» п. 3: «напоминание видит и отменяет только он».

**Рекомендация:** Исключить `reminder_item` из кэширования вариантов. Варианты решения:
1. **Отключить кэширование для кадров с напоминаниями:** если у сотрудника есть напоминание, рендерить кадр отдельно (без кэша).
2. **Добавить `user_id` в ключ кэша:** но это уничтожит кэширование для напоминаний (каждый сотрудник получит свой кадр).
3. **Рендерить напоминание отдельно от кадра:** передать `reminder_item` через OOB-HTML или отдельный вызов, не затрагивая кэш кадра.

**Вердикт круга 2:** переход к этапу 3 **заблокирован** до устранения утечки.

## Круг 3 — устранение блокирующего замечания (коммиты 1abd8f5, 2bc33f8)

### Изменения

**Коммит 1abd8f5** — revert коммита 9ef46a2:
- `backend/apps/messenger/services/live.py`: удалены импорт `reminder_service`, вызов `pending_for`, формирование `reminder_item`.
- `backend/templates/messenger/_frame_message.html`: удалены строка ожидающего напоминания и `{% include "_reminder.html" %}`.
- Живой кадр больше не содержит персональных данных напоминания и не кэширует их между получателями.

**Коммит 2bc33f8** — изменение теста `test_same_output_on_page_frame_and_notification_text`:
- `backend/tests/test_messenger_text.py:440-443`: сравнение страницы и живого кадра теперь идёт по `div.messenger-message-text` (текст сообщения), а не по всему `<article>`.
- Комментарий теста (строка 440): «одинаковый вывод: текст сообщения, ссылки и упоминания совпадают (меню действий у страницы и кадра своё)».
- Меню действий у страницы и кадра намеренно разное: кадр не показывает правку/удаление и напоминание.

### Проверка

1. **grep по `reminder` в `live.py` и `_frame_message.html`**: пуст — напоминания полностью удалены из живого кадра.
2. **Утечка через `_variants`**: устранена — `_frame` больше не вызывает `pending_for(person, ...)`, кадр не зависит от конкретного сотрудника.
3. **Тест `test_same_output_on_page_frame_and_notification_text`**: сравнивает `div.messenger-message-text` (строки 441-443), проходит.
4. **Другие блокирующие замечания**: отсутствуют.

### Вердикт круга 3

**Блокирующее замечание закрыто.** Утечка напоминаний через кэш вариантов устранена полным удалением напоминаний из живого кадра. Тест сравнения страницы и кадра исправлен: сравнивается текст сообщения, а не вся разметка.

**Переход к этапу 3 разрешён.**
