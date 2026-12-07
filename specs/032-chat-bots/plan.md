---
id: PLAN-032
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-032, ADR-0032, CONST
основан_на: SPEC-032 sha256:c9fd7c76f6afdf0695bcc29d3c68796cfb2b1b38103df5fea6538f59e6fcc4f0
подпись: Максим | 2026-12-07T08:02+03:00 | sha256:3ad6cdb5fa9fb1d3e9b198201cd0d55777b7453d7d8009e4e27b769b0acaace2
---

# План среза 032: чат-боты

Срез добавляет ботов как участников личного, группового и общего чата:
отдельные таблицы бота, участия, команд и доставок; третий вид автора
сообщения; маркер `@[b<id>]`; HTTPS-вебхук через очередь; API бота для
отправки сообщений и регистрации команд; страницу управления с правом
`bots.manage`. Всё живёт в `apps.messenger`: бот разделяет чат, сообщение,
состав, уведомления и поиск. Новых приложений, библиотек и внешних
сервисов нет. Секреты — только `***`.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| стек-бэкенд | Django, PostgreSQL, RQ, Channels; новых пакетов нет | нет |
| стек-интерфейс | шаблоны Django, HTMX, Bootstrap, существующий JS | нет |
| модуль-приложение | боты — часть `apps.messenger`; ядро не импортирует модели мессенджера; внешнее — через `integrations.channel` | нет |
| настройка-без-кода | токен, адрес, состояние и участие — данные; права, меню и cron — миграции данных | нет |
| интеграции-через-адаптеры | вебхук — `BotDelivery` + RQ + повторы + журнал; входящее сначала сохраняется | нет |
| аудит-изменений | жизненный цикл бота и токен журналируются; без секрета и текста сообщений | нет |
| секреты-вне-кода | токен генерируется, в базе хэш и шифрованная копия; в репозиторий не попадает | нет |
| секреты-в-url | токен — только заголовком `Authorization`; на странице один раз | нет |
| пдн-152фз | во внешний сервис уходит минимум полей; предупреждение и подтверждение при создании | нет |
| тест-на-требование | у каждого FR — задача и тест; приёмка в браузере | нет |

## Технический контекст

- Модели мессенджера — `backend/apps/messenger/models.py:14–282`;
  последняя миграция — `messenger 0005_messagereminder`.
- Отправка — `backend/apps/messenger/services/messages.py:44–60`;
  уведомления — `notify_rules.py:17–46,97–110`; непрочитанное —
  `unread.py:148–158`; поиск — `search.py:31–75`; строка сообщения —
  `backend/templates/messenger/_message.html:8`; название личного диалога —
  `services/page.py:33–50`.
- Упоминания и вывод — `services/mentions.py:17–30`,
  `services/text.py:16–17`; предел — `check_text` в `messages.py:32–41`.
- Транспорт — `backend/apps/integrations/channel.py:65–119` (без
  перенаправлений, таймаут и коды разложены); образец очереди —
  `backend/apps/notify/services/delivery.py:36–59,117–188`.
- Шифрование и коды — `backend/apps/core/services/crypto.py:25–44`.
- Меню — `backend/apps/messenger/extensions.py:15–19`; права, роли и
  `PortalModule` — миграции ядра (`core/migrations/0022_portal_search.py:21–27`,
  `0023_disk_documents.py:8–19`); cron — `backend/config/cron.py:89–158`.
- Точные числа до среза: права **35**, cron **44**, `POINTS` **34**,
  меню администратора **34**, уведомления **66**, `StoredFile` **11**.

## Модель данных `messenger 0006_chat_bots`

### `Bot`

| Поле | Тип | Правила |
|---|---|---|
| `name` | `CharField(100)` | 1–100, уникально среди неудалённых без учёта регистра |
| `webhook_url` | `URLField(500)` | только `https`, порт 443, без учётных данных |
| `state` | `CharField(16)` | `active`, `disabled` |
| `token_hash` | `CharField(64, null, unique)` | SHA-256 открытого токена; `null` — токен стёрт при удалении |
| `token_encrypted` | `TextField` | Fernet-копия для заголовка вебхука |
| `created_by` | FK `User` PROTECT | автор создания |
| `created_at`, `updated_at` | `DateTimeField` | — |
| `deleted_at` | `DateTimeField(null)` | мягкое удаление |

Ограничения: `UniqueConstraint(Lower("name"), condition=deleted_at is null,
name="messenger_bot_name_uniq")`; индексы `(state, deleted_at)`, `(created_by)`.
`default_permissions = ()`; `related_name`: `chats`, `commands`, `deliveries`,
`messages`.

### `BotChat`

| Поле | Тип | Правила |
|---|---|---|
| `bot` | FK `Bot` CASCADE | — |
| `chat` | FK `Chat` CASCADE | личный, групповой или общий |
| `added_by` | FK `User` PROTECT | кто добавил |
| `added_at` | `DateTimeField` | — |

Уникальность `(bot, chat)` — `messenger_botchat_uniq`; индекс `(chat, bot)`.

### `BotCommand`

| Поле | Тип | Правила |
|---|---|---|
| `bot` | FK `Bot` CASCADE | — |
| `name` | `CharField(32)` | `[a-z0-9_]{1,32}`, хранится в нижнем регистре |
| `created_at` | `DateTimeField` | — |

Уникальность `(bot, name)` — `messenger_botcmd_uniq`. Команда без слэша;
слэш добавляет пользователь в тексте.

### `BotDelivery`

| Поле | Тип | Правила |
|---|---|---|
| `bot` | FK `Bot` PROTECT | получатель |
| `chat` | FK `Chat` CASCADE | — |
| `message` | FK `Message` CASCADE | причина |
| `trigger` | `CharField(16)` | `private`, `mention`, `command` |
| `command` | `CharField(32, blank)` | имя для `command` |
| `state` | `CharField(16)` | `waiting`, `sending`, `sent`, `failed`, `skipped` |
| `due_at`, `enqueued_at`, `lease_until` | `DateTimeField(null)` | очередь |
| `attempts` | `PositiveSmallIntegerField` | число попыток |
| `log` | `JSONField` | попытки: время, код, класс ошибки; без текста |
| `reason` | `CharField(32, blank)` | причина отказа |
| `created_at` | `DateTimeField` | — |

Уникальность `(bot, message)` — `messenger_botdelivery_uniq` (одна доставка
на сообщение). Индексы `(state, due_at)` и `(bot, -created_at)`.

### `Message`: третий вид автора

- Добавляется `bot = FK("Bot", PROTECT, null, related_name="messages")`.
- Старое ограничение `messenger_message_system_chk` удаляется; новое
  `messenger_message_author_chk`:
  `(is_system=True & author is null & bot is null) | (is_system=False &
  ((author is not null & bot is null) | (author is null & bot is not null)))`.
- Индекс `(bot, -created_at)` под историю личного диалога с ботом.

Личный диалог с ботом — строка `Chat(kind="personal")` с
`pair_key = "u<user_id>:b<bot_id>"`, строкой `ChatMember` сотрудника и
строкой `BotChat` бота; название даёт `page.chat_title`. Схема `Chat` не
меняется.

## Службы мессенджера

- `services/bots.py` — создание, правка, смена токена, включение,
  выключение и мягкое удаление; проверка адреса; участие; выдача списка
  ботов для поиска и «@»; проверка токена; предел 60 сообщений в минуту.
- `services/bot_messages.py` — определение триггера (`private`, `mention`,
  `command`), создание `BotDelivery` после фиксации, сборка полезной
  нагрузки и отправка попытки; состояние и повтор.
- `services/bot_commands.py` — регистрация, удаление и маршрут команд.
- `services/messages.py` — общий путь создания сообщения: `send` (сотрудник),
  `send_as_bot` (бот), `send_system` (системная запись); одна проверка
  текста, цитаты и вектора поиска.
- `services/mentions.py` — третий маркер `@[b<id>]`, предел по людям и
  ботам; `services/text.py` — вывод имени бота без ссылки на карточку.
- `services/notify_rules.py` — автор-бот в тексте уведомления, склейка
  учитывает сообщения ботов; `services/page.py` — название личного диалога
  с ботом и состав с ботами; `services/search.py` — левое соединение и имя
  бота.

## Вебхук

1. `messages.send` после фиксации зовёт `bot_messages.on_message`; тот
   проверяет активного бота, `BotChat` и триггер, создаёт `BotDelivery`
   (`waiting`, `due_at=now`) и ставит `tasks.bots_send(delivery_id)` в
   очередь `notify`.
2. `bots_send` берёт строку под замком короткой транзакцией, отправляет вне
   транзакции и вторым коротким шагом пишет итог. Попытки: сразу, 1 мин,
   5 мин, 15 мин, 1 ч; предел 24 часа. 2xx — `sent`; 400/401/403/404/410 —
   `failed`; 429, 5xx, таймаут, сеть — повтор; иное — `failed`.
3. Перед каждой отправкой адрес проверяется заново: `https`, порт 443,
   без учётных данных, все адреса хоста публичные; перенаправления не
   исполняются, таймаут 10 секунд, тело ответа читается не более 64 КБ и
   не сохраняется.
4. Полезная нагрузка: `delivery_id`, `event`, `command`, `bot{id,name}`,
   `chat{id,kind,title}`, `message{id,text,created_at,author{id,name}}`.
   Заголовки: `Content-Type: application/json`, `X-Bot-Token: <токен>`,
   `X-Bot-Delivery: <id>`; токен не логируется.
5. Удалённое до отправки сообщение — `skipped`; изменённое — уходит текущим
   текстом; удалённый бот или выход из чата — `skipped`.
6. `bots_tick` каждые 30 секунд возвращает просроченные `waiting` в очередь
   и снимает зависшие `sending`; `bots_retention` раз в сутки удаляет
   доставки старше 30 дней.

## API бота

| Метод и путь | Авторизация | Что делает | FR |
|---|---|---|---|
| `POST /api/bots/messages/` | `Authorization: Bearer <токен>` | отправить сообщение в чат, где есть бот | FR-1177 |
| `POST /api/bots/commands/` | то же | зарегистрировать команду | FR-1178 |
| `DELETE /api/bots/commands/<name>/` | то же | снять регистрацию | FR-1178 |

JSON: `{"chat_id": 12, "text": "…", "quote": 987}`; ответ
`{"id": 1234}` или `{"error": "код"}`. Ошибки: 400 — тело/текст/команда,
401 — нет или неверный токен, 403 — бот выключен, 404 — чужой чат,
429 — предел с `Retry-After`. Сравнение токена — по хэшу; CSRF для этих
адресов отключён; запросы не раскрывают существование чата. Файлы, правка
и удаление не принимаются.

## Страницы и меню

| Метод и путь | Право | Что делает | FR |
|---|---|---|---|
| `GET /settings/bots/` | `bots.manage` | список ботов, состояние, команды, последние доставки без текста | FR-1180 |
| `GET/POST /settings/bots/new/` | `bots.manage` | создание: имя, адрес, предупреждение и подтверждение | FR-1168, FR-1180 |
| `GET/POST /settings/bots/<id>/` | `bots.manage` | имя, адрес, состояние, участие в общем чате | FR-1180 |
| `POST /settings/bots/<id>/token/` | `bots.manage` | новый токен, показ один раз | FR-1179 |
| `POST /settings/bots/<id>/delete/` | `bots.manage` | мягкое удаление с подтверждением | FR-1184 |
| `POST /settings/bots/<id>/general/` | `bots.manage` | добавить/убрать из общего чата | FR-1181 |
| `POST /messenger/chats/` (`bot=<id>`) | участие | личный диалог с ботом | FR-1171 |
| `POST /messenger/chats/<id>/members/` (`bots[]`) | создатель | добавить/убрать бота в группе | FR-1181 |
| `GET /messenger/people/?q=` | участие | активные боты в поиске «Написать» | FR-1171 |

Меню: пункт «Чат-боты» (`bots.manage`, order 67, значок настроек).
Форма создания показывает предупреждение о передаче текста и имени автора
во внешний сервис; без отметки бот не создаётся.

## Права, меню, cron, модуль

- Миграция `core 0024_bots`: право `bots.manage` (35 → 36); выдача
  «Администратору портала»; строка `messenger` в `PortalModule` получает
  префиксы `/settings/bots/` и `/api/bots/`.
- Пункт меню администратора 34 → 35; `POINTS` 34 без изменений.
- Cron 44 → 46: `bots_tick` (`notify`, каждые 30 секунд, `job_timeout=120`)
  и `bots_retention` (`maintenance`, `25 4 * * *`, `job_timeout=600`).
- Каталог уведомлений 66 без изменений; новых видов нет.
- Назначения `StoredFile` 11 без изменений: файлов у ботов нет.

## Этапы

### Этап 1. Модели, токен, адрес, права, меню

- T-32001: `messenger 0006_chat_bots` — `Bot`, `BotChat`,
  `BotCommand`, `BotDelivery`, `Message.bot` и новое ограничение автора;
  тесты ограничений, индексов и мягкого удаления.
- T-32002: `core 0024_bots` — право, роль, префиксы модуля; тесты прав и
  реестра модулей.
- T-32003: `services/bots.py` — создание, правка, токен (хэш + Fernet),
  включение, выключение, удаление; проверка адреса `https`, порт 443,
  публичные адреса; тесты токена и SSRF.
- T-32004: меню «Чат-боты», страницы списка/создания/правки/токена/
  удаления и общего чата; предупреждение и подтверждение; тесты доступа.
- T-32005: журнал жизненного цикла бота и подписи журнала; тесты без
  токена и текста.

### Этап 2. Участие, сообщения, упоминания, уведомления, поиск

- T-32006: `messages.send_as_bot` и общий путь создания; тесты автора,
  ограничения и вектора поиска.
- T-32007: `BotChat` и участие: личный диалог из «Написать», добавление в
  группу создателем, общий чат со страницы бота; тесты доступа и истории.
- T-32008: `mentions`/`text` — маркер `@[b<id>]`, подсказка «@», предел
  людей и ботов; тесты разбора, вывода и предела.
- T-32009: `page.chat_title`, строка сообщения и состав с ботами; тесты
  личного диалога, группы и общего чата.
- T-32010: `notify_rules` и склейка с автором-ботом; `search` с левым
  соединением; тесты уведомлений, склейки и поиска.

### Этап 3. Вебхук, API, повторы

- T-32011: `bot_messages.on_message` — триггеры, одна доставка на
  сообщение, приоритет `command`; тесты личного, упоминания, команды и
  отсутствия доставок.
- T-32012: отправка вебхука через `integrations.channel`, проверка адреса
  при каждой отправке, заголовки, предел тела ответа; тесты успеха,
  4xx/5xx, таймаута и SSRF.
- T-32013: повторы, аренда, `bots_tick`, `bots_retention`; тесты лестницы,
  24 часов, зависших строк и очистки 30 дней.
- T-32014: `POST /api/bots/messages/` — токен, участие, текст, цитата,
  предел 60/мин, ошибки; тесты 401/403/404/429 и живого кадра.
- T-32015: `POST/DELETE /api/bots/commands/` — регистрация, уникальность,
  маршрут; тесты команд и приоритета.

### Этап 4. Стенд, E2E, точные списки, приёмка

- T-32016: обновить точные тесты прав 36, cron 46, меню 35, `POINTS` 34,
  уведомлений 66, `INSTALLED_APPS`, префиксов модуля.
- T-32017: E2E — создание бота и показ токена; личный диалог и ответ через
  API; упоминание и команда в группе; 360 px.
- T-32018: полный прогон, браузеры, отчёты ревью и приёмки, HANDOFF.

## Проверки и точные списки

- Полный прогон — под замком `crm-work/slice032/test.lock`, через
  `systemd-run --user` с `TimeoutStartSec=43200`, `systemd-inhibit`,
  файлами `full.status`, `full.log`, `full.exit`.
- E2E — `crm-work/slice032/browser/run-t32.sh <browser>`; браузеры
  chromium/firefox/edge/yandex.
- Права 35 → 36: `test_lists_seed.py`, `test_feed_seed.py`,
  `test_permissions`, `test_org_permissions`.
- Cron 44 → 46: `test_lists_deploy.py`, `tests/*_deploy.py`.
- Меню администратора 34 → 35: `test_tasks_deploy.py:297`,
  `test_instructions_deploy.py:214`, `test_messenger_deploy.py:509`.
- `POINTS` 34, уведомления 66, `StoredFile` 11 — без изменений, но
  сверить точными тестами.
- Новые тесты: `tests/test_bots_models.py`, `test_bots_access.py`,
  `test_bots_messages.py`, `test_bots_mentions.py`, `test_bots_notify.py`,
  `test_bots_search.py`, `test_bots_delivery.py`, `test_bots_api.py`,
  `test_bots_pages.py`, `test_bots_audit.py`; имена — по образцу
  мессенджера.
- Стенд: миграции `messenger 0006`, `core 0024`; пересобрать `web`,
  `web-heavy`; worker-контейнеры пересоздать, если меняется очередь
  `notify`; статика — после `build nginx`.

## Откат

- Миграции обратимы: удаление таблиц ботов и поля `Message.bot`;
  возврат ограничения `messenger_message_system_chk`; удаление права
  `bots.manage`, пункта меню и префиксов модуля; снятие двух задач cron.
- Данные ботов при откате теряются; сообщения сотрудников и история
  остаются. Стенд не сбрасывается без решения владельца.
- Выключение модуля «Мессенджер» закрывает страницы и API, не удаляя
  строки.