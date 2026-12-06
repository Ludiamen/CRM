---
id: REV-PLAN-030
вид: отчёт
статус: черновик
версия: 1
проверяет: PLAN-030 sha256:f970d99a965566d536d9aba7872c556e50affc5f48a9e40b55bf67c323af89c4
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью PLAN-030 (план среза 030: напоминание о сообщении)

## Вердикт

**План выдерживает ворота.** Спека, ADR и конституция соблюдены; все
FR-1137…FR-1148 и NFR-831…NFR-836 закрыты задачами, службами и тестами.
Точные списки (каталог 65 → 66, cron 42 → 43, права 31 и меню 32 не
меняются) совпадают с фактом в коде. Имена ограничений ≤ 30 знаков. Миграция
0005 — следующая после 0004. Порядок 82 свободен. Каналы по умолчанию
портал+почта совпадают с существующими видами мессенджера. Блок
`apps.is_installed("apps.messenger")` в `cron.py` существует. Точки в
`message_items`, `messages.delete`, `urls.py`, `audit_labels.py` — все
нужные места указаны. Четыре мелких замечания — ниже; ни одно не блокирует
переход в «на-проверке».

## Таблица замечаний

| № | Тип | Где | Суть | Критичность |
|---|---|---|---|---|
| 1 | Паттерн кода | § «Модель данных» | Не указан `default_permissions = ()` — есть у каждой модели в `messenger/models.py` (строки 37, 91, 115, 142, 174, 197, 221, 237, 251). Исполнитель добавит по образцу. | низкая: устоявшийся паттерн, план не обязан повторять |
| 2 | Паттерн кода | § «Модель данных» | Не указаны `related_name` для FK `message` и `user` — в плане есть (`related_name="reminders"` и `related_name="message_reminders"`), но у существующих моделей мессенджера часто `related_name="+"`. Исполнитель применит указанные в плане. | низкая |
| 3 | Точка расширения | § «Технический контекст» строка 45 | План говорит «`messenger.reminder_created` в `audit_labels.py`, тип объекта `messenger.message`». Текущий `audit_labels.py:28` содержит только `messenger.chat` и `messenger.settings` в `object_types`. Исполнитель добавит оба ключа — это штатная правка. | низкая: план описывает, что нужно добавить |
| 4 | Точка расширения | § «Контракты» строки 112–113 | Пути `POST /messenger/messages/<id>/remind/` и `/remind/cancel/` — в текущем `urls.py` их нет, исполнитель добавит по образцу `message_edit` и `message_delete` (строки 32–33). | низкая: план описывает, что нужно добавить |

## Проверка по пунктам задания

### 1. Полнота покрытия SPEC-030

Все 12 FR (FR-1137…FR-1148) и 6 NFR (NFR-831…NFR-836) покрыты:

| Требование | Задачи плана | Тесты | Статус |
|---|---|---|---|
| FR-1137 (модель) | § «Модель данных», § «Службы» (set_reminder) | T-30001, T-30002 | ✓ |
| FR-1138 (меню, доступ) | § «Контракты», § «Страницы» | T-30010, T-30011 | ✓ |
| FR-1139 (пресеты, своё время) | § «Службы» (PRESETS, validate_moment) | T-30002, T-30012 | ✓ |
| FR-1140 (отмена, замена) | § «Службы» (cancel_reminder, set_reminder) | T-30003, T-30010 | ✓ |
| FR-1141 (вид, доставка) | § «Службы» (text_for, run), § «Контракты» | T-30004, T-30005, T-30006 | ✓ |
| FR-1142 (обход) | § «Службы» (run) | T-30006 | ✓ |
| FR-1143 (удаление, потеря доступа) | § «Службы» (cancel_for_message, run) | T-30003, T-30006 | ✓ |
| FR-1144 (журнал, приватность) | § «Службы» (set_reminder, text_for) | T-30002, T-30005 | ✓ |
| FR-1145 (каталог, cron) | § «Технический контекст», § «Службы» | T-30005, T-30007, T-30008 | ✓ |
| FR-1146 (тесты) | § «Проверка» | T-30008, T-30015, T-30016 | ✓ |
| FR-1147 (доступность) | § «Страницы» | T-30012, T-30014 | ✓ |
| FR-1148 (границы, откат) | § «Вне плана», § «Проверка» | T-30009, T-30018 | ✓ |
| NFR-831 (без N+1) | § «Службы» (pending_for) | T-30004, T-30013 | ✓ |
| NFR-832 (одна отправка) | § «Модель данных» (уникальный индекс), § «Службы» (select_for_update, FOR UPDATE SKIP LOCKED) | T-30001, T-30002, T-30006 | ✓ |
| NFR-833 (приватность текста) | § «Службы» (text_for, still_relevant) | T-30004, T-30005 | ✓ |
| NFR-834 (производительность) | § «Службы» (run, не больше 200) | T-30006, T-30018 | ✓ |
| NFR-835 (обратимая миграция) | § «Модель данных» (каскады) | T-30001, T-30003, T-30009 | ✓ |
| NFR-836 (нет новых библиотек) | § «Вне плана» | T-30014 | ✓ |

Лишних требований нет.

### 2. Техническая осуществимость

#### Модель и миграция

- Миграция `messenger 0005` — следующая после `0004_pin_cascade.py` ✓
- Имена ограничений ≤ 30 знаков (CONTRACT-008, решение К5):
  - `messenger_remind_pending_uniq` — 29 знаков ✓
  - `messenger_remind_due_idx` — 24 знака ✓
  - `messenger_remind_user_idx` — 25 знаков ✓
- Частичный уникальный индекс по `(message, user)` при `state="pending"` —
  паттерн уже используется: `MessageReaction` (`models.py:223`), `ChatPin`
  (`models.py:239`) ✓
- Каскады от `Message` и `User` — стандартный паттерн (`on_delete=models.CASCADE`) ✓

#### Вид уведомления

- Порядок 82 свободен: 80 и 81 заняты видами мессенджера
  (`notify_kinds.py:23,34`), следующий занятый — 110 (`core.new_device`) ✓
- Каналы по умолчанию `("portal", "email")` — совпадают с
  `messenger.message` и `messenger.mention` (`notify_kinds.py:24,35`) ✓
- `still_relevant` — паттерн есть у всех видов (`notify_rules.py:128`,
  `feed/notify_kinds.py:111`) ✓

#### Cron

- Блок `apps.is_installed("apps.messenger")` в `cron.py:90–94` существует ✓
- Очередь `notify` — используется для минутных обходов (`cron.py:67,86,135`) ✓
- Cron 42 → 43: тест `test_lists_deploy.py:169` утверждает `len(entries) == 42` ✓

#### Службы

- `FOR UPDATE SKIP LOCKED` — образец в `feed/services/reminders.py:34` ✓
- Своя транзакция на напоминание — образец в
  `feed/services/reminders.py:126` (`with transaction.atomic():` внутри
  цикла) ✓
- `dispatch.create` — существует в `notify/services/dispatch.py:123` ✓
- `object_ref="messenger.reminder:<id>"` — новый формат, не конфликтует с
  существующими (`messenger.chat:<id>`, `feed.post:<id>`) ✓
- `text.snippet` — существует в `services/text.py:98`, обёртка над
  `core_text.snippet` ✓
- `page.chat_title` — существует в `services/page.py:33` ✓
- `members.get_chat` / `members.is_member` — существуют в
  `services/members.py:71–88, 126–131` ✓

#### Точки в коде

- `message_items` в `views/pages.py:123` — функция существует, нужно
  добавить `reminder` и `reminder_presets` ✓
- `messages.delete()` в `services/messages.py:96` — существует, нужно
  вызвать `cancel_for_message` в транзакции ✓
- `urls.py` — нужно добавить пути по образцу `message_edit` и
  `message_delete` (строки 32–33) ✓
- `audit_labels.py` — нужно добавить `messenger.reminder_created` в
  `actions` и `messenger.message` в `object_types` (текущие — строки 11–18,
  28) ✓

### 3. Механизм обхода

- `FOR UPDATE SKIP LOCKED` — есть в `feed/services/reminders.py:34` ✓
- Своя транзакция на запись — есть в `feed/services/reminders.py:126` ✓
- `dispatch.create` — есть в `notify/services/dispatch.py:123` ✓
- `object_ref="messenger.reminder:<id>"` — новый формат, не конфликтует ✓
- Собственный `still_relevant` — паттерн есть у всех видов ✓
- Защита от дублей — `FOR UPDATE SKIP LOCKED` + переход `pending → sent` в
  транзакции ✓
- Защита от потери доступа — проверка живости и участия под замком ✓

### 4. Счётчики и тесты

- Каталог 65 → 66: `test_messenger_deploy.py:487`, `test_messenger_notify_2.py:249` ✓
- Cron 42 → 43: `test_lists_deploy.py:169` ✓
- Права 31 и меню 32 не меняются — подтверждено HANDOFF и ADR-0029 ✓
- Тесты для обновления: `test_notify_catalog*`, `test_notify_prefs`,
  `test_extensions`, `test_messenger_deploy`, `test_messenger_notify_2`,
  `test_permissions`, `test_org_permissions` — все перечислены в § «Проверка» ✓

### 5. Этапы и задачи

- Три этапа: модель/службы/вид/cron → интерфейс → E2E/прогон/приёмка ✓
- Каждый этап завершается задачей `[review]` (T-30030, T-30031, T-30032) ✓
- Преамбула TASKS-030 фиксирует: «Этапы последовательны, общий файл — один
  автор. Каждый этап: RED по точным селекторам, реализация, GREEN,
  независимое ревью, коммит.» ✓
- Замок `crm-work/slice030/test.lock`, долгие прогоны — `systemd-run --user`,
  сброс стенда — по решению владельца ✓

### 6. Сверка с конституцией

Таблица плана (строки 19–30) проверяет все инварианты:

| Инвариант | Соблюдение |
|---|---|
| стек-бэкенд | Django 5, PostgreSQL ✓ |
| стек-интерфейс | шаблоны Django, HTMX, Bootstrap ✓ |
| модуль-приложение | модель и службы в `apps.messenger`, без импортов `feed/tasks/lists/servicedesk` ✓ |
| настройка-без-кода | время и каналы — данные, не константы ✓ |
| аудит-изменений | `messenger.reminder_created` без текста ✓ |
| пдн-152фз | отрывок только в портале получателю ✓ |
| секреты-вне-кода | новых секретов нет ✓ |
| sql-только-параметры | ORM, блокирующая выборка — литерал плана с параметрами ✓ |
| тест-на-требование | у каждого FR — задача и тест ✓ |
| эталон-не-копия | поведение по SRC-323, свои тексты и вид ✓ |

Нарушений нет.

### 7. Риски

Таблица рисков (строки 186–195) покрывает все существенные случаи:

- N+1 напоминаний — `pending_for` одним запросом ✓
- Две одновременные постановки — частичный уникальный индекс + `select_for_update` ✓
- Двойная отправка — `FOR UPDATE SKIP LOCKED`, переход в транзакции ✓
- Удаление между выборкой и отправкой — проверка живости и участия ✓
- Отрывок с разметкой — `text.snippet` по исходному тексту ✓
- Хрупкие тесты — обновить одним этапом ✓
- Часовой пояс — `ZoneInfo("Europe/Moscow")` ✓
- Email после потери доступа — `still_relevant` ✓

Все риски снимаются.

### 8. Вне плана

§ «Вне плана» (строки 199–203) явно исключает:

- Напоминание о чате, повторяющиеся напоминания, «отложить», страница «Мои напоминания» ✓
- Новые права, роли, пункты меню и приложения ✓
- Изменение текстов существующих видов и задач cron ✓
- Сброс стенда — только по решению владельца ✓

Совпадает со SPEC-030 и ADR-0029.

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие плану |
|---|---|---|---|
| `backend/apps/messenger/migrations/` | — | Последняя миграция — `0004_pin_cascade.py` | План: `messenger 0005` — верно |
| `backend/apps/messenger/models.py` | 37, 91, 115, 142, 174, 197, 221, 237, 251 | `default_permissions = ()` у всех моделей | План не указывает, но паттерн есть |
| `backend/apps/messenger/models.py` | 223 | `messenger_reaction_msg_user` — 28 знаков | Имена ≤ 30 знаков — образец |
| `backend/apps/messenger/notify_kinds.py` | 23, 34 | `order=80`, `order=81` | План: порядок 82 свободен — верно |
| `backend/apps/messenger/notify_kinds.py` | 24, 35 | `default_channels=("portal", "email")` | План: те же каналы — верно |
| `backend/apps/messenger/services/messages.py` | 96 | `def delete(message, author)` | План: вызвать `cancel_for_message` — верно |
| `backend/apps/messenger/services/messages.py` | 101 | `with transaction.atomic():` | План: «в той же транзакции» — верно |
| `backend/apps/messenger/services/members.py` | 71–88 | `is_member(user, chat)` | План: проверка участия — верно |
| `backend/apps/messenger/services/members.py` | 126–131 | `get_chat(user, chat_id)` → `Http404` | План: 404 для не-участника — верно |
| `backend/apps/messenger/services/text.py` | 98 | `def snippet(text, limit, *, expand=None)` | План: `text.snippet(message.text, 100)` — верно |
| `backend/apps/messenger/services/page.py` | 33 | `def chat_title(chat, viewer=None)` | План: `page.chat_title` — верно |
| `backend/apps/messenger/views/pages.py` | 123 | `def message_items(messages, user, chat=None)` | План: добавить `reminder` и `reminder_presets` — верно |
| `backend/apps/messenger/urls.py` | 32–33 | `message_edit`, `message_delete` | План: добавить `remind` и `remind/cancel` по образцу — верно |
| `backend/apps/messenger/audit_labels.py` | 11–18 | `actions` — 6 действий | План: добавить `messenger.reminder_created` — верно |
| `backend/apps/messenger/audit_labels.py` | 28 | `object_types` — `messenger.chat`, `messenger.settings` | План: добавить `messenger.message` — верно |
| `backend/config/cron.py` | 90–94 | `if apps.is_installed("apps.messenger"):` | План: регистрация в этом блоке — верно |
| `backend/apps/feed/services/reminders.py` | 34 | `FOR UPDATE SKIP LOCKED` | План: тот же паттерн — верно |
| `backend/apps/feed/services/reminders.py` | 126 | `with transaction.atomic():` внутри цикла | План: своя транзакция на напоминание — верно |
| `backend/apps/notify/services/dispatch.py` | 123 | `def create(kind_code, drafts)` | План: `dispatch.create("messenger.reminder", [Draft])` — верно |
| `backend/tests/test_lists_deploy.py` | 169 | `assert len(entries) == 42` | План: cron 42 → 43 — верно |
| `backend/tests/test_messenger_deploy.py` | 487 | `assert len(catalog) == 65` | План: каталог 65 → 66 — верно |
| `backend/tests/test_messenger_notify_2.py` | 249 | `assert len(catalog) == 65` | План: каталог 65 → 66 — верно |
| `backend/tests/test_permissions.py` | — | Существует | План: прогнать без изменений — верно |
| `backend/tests/test_org_permissions.py` | — | Существует | План: прогнать без изменений — верно |

## Итого

План готов к переходу в статус «на-проверке». Четыре замечания низкой
критичности — паттерны кода и точки расширения; исполнитель учтёт их при
реализации. Все FR/NFR покрыты, точные списки верны, имена ограничений ≤ 30
знаков, миграция 0005 — следующая после 0004, порядок 82 свободен, каналы по
умолчанию совпадают, блок cron существует, все нужные точки в коде указаны.
Риски покрыты, инварианты конституции соблюдены.
