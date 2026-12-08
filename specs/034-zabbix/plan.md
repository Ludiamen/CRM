---
id: PLAN-034
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-034, ADR-0034, CONST
основан_на: SPEC-034 sha256:ef401bcfd596a5e6305b34ce6f23479fe4eaf062c8ee2d482cfcbf427a32b1e8
подпись: Максим | 2026-12-08T07:44+03:00 | sha256:0622844825f43635a41d4ff40b3db2c28a8fc02141fdd7533f7f5de9094f77ec
---

# План среза 034: заявки из Zabbix (CAP-40)

Срез добавляет приём webhook-событий Zabbix и превращает их в обычные
заявки сервис-деска. Всё новое живёт в приложении
`apps.integrations.zabbix`: настройки интеграции, журнал событий, приём
`POST /api/zabbix/events/`, страница `/settings/zabbix/` и ночная очистка.
Сервис-деск получает четвёртый канал `zabbix` и системный режим закрытия;
SLA, автораспределение, лента, поиск и журнал остаются общими. Новых
библиотек, точек расширения и видов уведомлений нет. Секреты — только `***`.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| стек-бэкенд | Django 5.2, PostgreSQL, RQ, общий кэш Valkey; новых пакетов нет | нет |
| стек-интерфейс | шаблон Django `settings/zabbix.html`, HTMX и Bootstrap портала | нет |
| модуль-приложение | новый `apps.integrations.zabbix`; заявку создаёт и закрывает `servicedesk`, ядро не импортирует адаптер | нет |
| интеграции-через-адаптеры | Zabbix подключён отдельным приложением; `tickets.create` получает канал, а не второй путь создания | нет |
| настройка-без-кода | очередь, включённость, токен и список адресов — данные страницы `/settings/zabbix/`, не код | нет |
| секреты-вне-кода | токен 32 байта генерируется, в базе только SHA-256, открытое значение показывается один раз | нет |
| секреты-в-url | токен только в заголовке `Authorization`; ссылка Zabbix сохраняется без логина и пароля | нет |
| sql-только-параметры | ORM, `select_for_update`, фильтры параметрами | нет |
| аудит-изменений | `zabbix.settings_changed/event_opened/event_closed/event_duplicate/event_rejected`; без токена, тела и ПДн | нет |
| пдн-152фз | в событии только технические поля; системный заявитель без почтового ящика; письма ему не шлются | нет |
| двухфакторная-авторизация | страница настроек — обычный вход сотрудника с TOTP; webhook — machine-to-machine, без сессии | нет |
| тест-на-требование | 12 FR и 9 NFR; у каждого FR — задача и тест; приёмка в браузере и на стенде | нет |
| эталон-не-копия | поведение по SPEC-034, свои тексты, шаблон и значки | нет |

## Технический контекст

- Заявки: каналы `mail`, `form`, `staff` (`backend/apps/servicedesk/services/tickets.py:22`),
  создание `tickets.create` (`backend/apps/servicedesk/services/tickets.py:162`),
  источник по `Source.system_code` (`backend/apps/servicedesk/services/tickets.py:199`),
  письмо-подтверждение (`backend/apps/servicedesk/services/tickets.py:246`).
- Закрытие: `closing.close` (`backend/apps/servicedesk/services/closing.py:80`)
  и автоматическое закрытие с `actor=None` (`backend/apps/servicedesk/services/closing.py:197`);
  статусы формы закрытия — `dictionaries.closing_statuses`
  (`backend/apps/servicedesk/services/dictionaries.py:281`).
- Очереди: `marked_units`, `is_queue`, `default_unit_id`
  (`backend/apps/servicedesk/services/queues.py:28`, `:34`, `:102`).
- Модели: `Source` (`backend/apps/servicedesk/models.py:100`), `Requester`
  (`backend/apps/servicedesk/models.py:236`), `Ticket` с `previous`
  (`backend/apps/servicedesk/models.py:352`). Данные установки источников —
  `backend/apps/servicedesk/migrations/0003_initial_data.py:23`.
- Внешний webhook: `bot_api._bot`, `_allowed`, `send_message`
  (`backend/apps/messenger/views/bot_api.py:35`, `:71`, `:84`): bearer-токен по
  SHA-256, `csrf_exempt`, предел 60/мин через `cache.incr`, ответы
  `{"error": "код"}`.
- Сеть и журнал: `ip_rules.parse_address` и `matches`
  (`backend/apps/core/services/ip_rules.py:29`, `:62`); `audit.record`
  (`backend/apps/core/services/audit.py:28`); адрес клиента —
  `request.client_ip` (`ClientIPMiddleware`).
- Права и меню: `CORE_MENU`, `require_permission`
  (`backend/apps/core/services/permissions.py:22`, `:168`); страница-образец
  `settings.portal` (`backend/apps/core/views/settings.py:31`).
- Точки расширения — `backend/apps/core/extensions.py:18` (34 точки);
  `apps.integrations.mail` в `INSTALLED_APPS` (`backend/config/settings.py:56`);
  маршруты — `backend/config/urls.py:5`; cron — `backend/config/cron.py:160`.
- Миграции до среза: `core 0025_collabs`, `org 0004_reports_announcements`,
  `servicedesk 0008_ticket_priority_order`. Точные числа до среза: права **37**,
  cron **46**, `POINTS` **34**, пунктов меню администратора **36**,
  видов уведомлений **66**, назначений `StoredFile` **11**.

## Модель данных

### `zabbix 0001_initial`

#### `ZabbixSettings`

| Поле | Тип | Правила |
|---|---|---|
| `enabled` | `BooleanField` | по умолчанию `False`; включение требует токена и непустого списка адресов |
| `queue` | FK `org.Unit` SET_NULL, null | пусто — очередь по названию «Мониторинг» |
| `token_hash` | `CharField(64, unique, null)` | SHA-256 открытого токена; `null` — токена нет |
| `allowed_ips` | `JSONField(default=list)` | канонизированные строки адресов и сетей IPv4/IPv6 |
| `updated_by` | FK `core.User` PROTECT, null | кто изменил настройку |
| `updated_at` | `DateTimeField(auto_now)` | когда изменили |

Одна строка `pk=1`, создаётся миграцией. `default_permissions = ()`;
открытое значение токена не хранится ни в каком виде.

#### `ZabbixEvent`

| Поле | Тип | Правила |
|---|---|---|
| `event_id` | `CharField(128, unique)` | идентификатор события Zabbix, основа идемпотентности |
| `state` | `CharField(16)` | `problem`, `resolved`; последнее известное состояние |
| `host` | `CharField(255)` | хост из события |
| `trigger` | `CharField(1000)` | триггер целиком; в тему заявки идёт усечённый до 255 |
| `severity` | `CharField(16)` | исходная важность строчными: `disaster`, `high`, `average`, `warning`, `information`, `info` |
| `occurred_at` | `DateTimeField` | время события; без смещения — московское |
| `ticket` | FK `servicedesk.Ticket` SET_NULL, null | связанная заявка |
| `result` | `CharField(16)` | `opened` или `closed` |
| `payload_hash` | `CharField(64)` | SHA-256 тела запроса; тело не хранится |
| `created_at` | `DateTimeField` | время записи, по нему идёт очистка |

Ограничения `zabbix_event_state_chk` (`problem`/`resolved`) и
`zabbix_event_result_chk` (`opened`/`closed`); индексы
`(host, trigger, -occurred_at)` — поиск предыдущей заявки, `(created_at)` —
срок хранения. `default_permissions = ()`.

### Данные установки (`zabbix 0001_initial`, шаг данных)

| Что | Значения |
|---|---|
| `Source` | `name="Zabbix"`, `name_key="zabbix"`, `system_code="zabbix"`, `order=50` |
| `Requester` | `email="zabbix@example.invalid"`, `full_name="Zabbix"`, `origin="ticket"`, подразделение пусто |
| `ZabbixSettings` | одна строка `pk=1`, `enabled=False`, очередь пуста, токена нет, адресов нет |

Оргструктура и отметка очереди «Мониторинг» миграцией не создаются: узел
заводит администратор. Обратный шаг удаляет `ZabbixSettings` и
`ZabbixEvent`, а `Source` и `Requester` — только если на них нет заявок.

### Порядок миграций

| Миграция | Зависит от |
|---|---|
| `zabbix 0001_initial` | `core 0025_collabs`, `org 0004_reports_announcements`, `servicedesk 0008_ticket_priority_order` |

Других миграций срез не добавляет: право `settings.portal` существует,
новых прав и строк реестра модулей нет.

## Службы и поток webhook

### `apps.integrations.zabbix`

- `apps.py` — `ZabbixConfig.ready()` регистрирует `menu_items` и
  `audit_labels`; приложение всегда включено и в отключаемые модули не
  входит.
- `models.py` — `ZabbixSettings`, `ZabbixEvent`.
- `services/settings.py` — `get`, `update`, `issue_token`, `rotate_token`,
  `revoke_token`, `parse_allowlist`, `is_configured`, `queue_unit_id`,
  `PriorityFor`. Строка одна, берётся `select_for_update`; смена и отзыв
  действуют сразу, потому что webhook читает строку при каждом запросе.
- `services/auth.py` — `bearer_token`, `settings_for_request`, `ip_allowed`,
  `rate_allowed`, `client_ip`. Токен сверяется по SHA-256; пустой список
  адресов — отказ; ключ счётчика — `zabbix:rate:<hash8>:<ip>`, TTL 70 секунд.
- `services/events.py` — `ingest`, `_duplicate`, `_open`, `_resolve`,
  `_previous_ticket`, `payload_hash`. Один вход для PROBLEM и RESOLVED;
  итог — `("opened"|"duplicate"|"closed"|"ignored", ticket|None)`.
- `views.py` — `events` (webhook) и `settings_page` (страница).
- `urls.py` — `api/zabbix/events/` и `settings/zabbix/`.
- `tasks.py` — `zabbix_retention`.
- `audit_labels.py` — подписи `zabbix.*`.
- `backend/templates/settings/zabbix.html` — форма настроек и токена.

### Изменения сервис-деска

- `tickets.CHANNELS` получает `zabbix`; `tickets.create` принимает
  `queue_id` для неслужебного канала (сейчас он учитывается только у
  `staff`), источник берётся по `system_code="zabbix"`, критичность
  приходит объектом `Priority`. Остальное — общий путь: номер, заявитель,
  SLA, автораспределение, лента, поиск, журнал и событие шины.
- `letters.send` сразу возвращает управление для источника `zabbix`:
  подтверждение, закрытие, ответ и оценка системному заявителю не шлются.
- `closing.close` получает общий внутренний шаг `_close(...)`; новый
  `closing.close_system(ticket, resolution="Восстановлено Zabbix")` закрывает
  без сотрудника: без проверки прав, `closed_by=None`, первый статус формы
  закрытия, цикл SLA — `SlaCycle.ClosedKind.AUTOCLOSED`, лента и событие шины
  общие, письма и ссылка оценки не создаются. Ручное закрытие заявки из
  Zabbix оценки тоже не создаёт (у системного заявителя нет ящика).
- `rating.create_link` не вызывается для источника `zabbix`.

### Поток запроса

1. Маршрут `POST /api/zabbix/events/`, `csrf_exempt`, только POST и
   `Content-Type: application/json`.
2. Читается строка `ZabbixSettings(pk=1)`. Нет строки или `enabled=False` —
   503 `{"error": "unavailable"}`, в журнал `zabbix.event_rejected` с
   причиной `disabled`.
3. Нет `token_hash` — 503, причина `not_configured`.
4. Заголовок `Authorization: Bearer <токен>`; scheme не `bearer`, токен пуст
   или SHA-256 не совпал — 401 `{"error": "unauthorized"}` без журнала.
5. Адрес клиента (`request.client_ip`) сверяется со списком сетей;
   несовпадение или пустой список — 403 `{"error": "forbidden"}` без журнала.
6. Предел 60 запросов в минуту на пару «токен + IP» через `cache.incr`;
   при отказе — 429 `{"error": "rate_limited"}` и `Retry-After: 70`.
7. `CONTENT_LENGTH` больше 65 536 байт — 400 `{"error": "bad_request"}`, тело
   не разбирается; затем читается тело (перехват `RequestDataTooBig`) и
   считается `payload_hash`.
8. Разбор JSON-объекта и полей; битый JSON, не-объект, пустое или
   отсутствующее поле, неизвестная важность, плохая ссылка или время — 400 и
   `zabbix.event_rejected` с причиной `bad_request` и известным `event_id`.
9. PROBLEM: быстрая проверка повтора по `event_id`; иначе в одной транзакции
   вставляется `ZabbixEvent` и вызывается `tickets.create`; нарушение
   уникальности — повтор. Очередь: настройка → отмеченная очередь
   «Мониторинг» → 503 `queue_missing` без строки события.
10. RESOLVED: известный `event_id` и открытая связанная заявка — закрытие
    `closing.close_system` и `state=resolved`, `result=closed`; неизвестный
    `event_id` или заявка уже закрыта — `ignored`, строка не меняется.
11. Ответ 200: `{"result": "opened", "ticket": 123}`; у `ignored` без
    события — `{"result": "ignored", "ticket": null}`.
12. Журнал пишется после фиксации основной транзакции; токен, тело, подпись,
    ссылка с параметрами и ПДн в записи не попадают.

## Контракты

| Метод и путь | Доступ | Что делает | FR |
|---|---|---|---|
| `POST /api/zabbix/events/` | bearer-токен + IP-список | PROBLEM/RESOLVED, ответ 200/400/401/403/429/503 | FR-1203…FR-1209 |
| `GET /settings/zabbix/` | `settings.portal` | состояние, очередь, адреса, наличие токена | FR-1201, FR-1202 |
| `POST /settings/zabbix/` (`action=save`) | `settings.portal` | включённость, очередь, список адресов | FR-1202 |
| `POST /settings/zabbix/` (`action=issue`) | `settings.portal` | выпуск токена, показ один раз | FR-1202, NFR-870 |
| `POST /settings/zabbix/` (`action=rotate`) | `settings.portal` | новый токен, прежний сразу недействителен | FR-1202, NFR-870 |
| `POST /settings/zabbix/` (`action=revoke`) | `settings.portal` | отзыв: `token_hash=null` | FR-1202 |

### Тело события

| Поле | Обязательное | Правила |
|---|---|---|
| `event_id` | да | строка 1–128 знаков |
| `status` | да | `PROBLEM` или `RESOLVED` |
| `host` | да | строка 1–255 |
| `trigger` | да | строка 1–1000 |
| `severity` | да | `Disaster`/`High` → «Высокая», `Average` → «Средняя», `Warning`/`Information`/`Info` → «Низкая»; иное — 400 |
| `occurred_at` | да | ISO-8601 без смещения, московское время |
| `url` | нет | только `http`/`https`, без логина и пароля, до 1000 знаков |

Неизвестные поля игнорируются. Тело не сохраняется: в базе только
`payload_hash`.

### Ответы

| Код | Тело | Когда |
|---|---|---|
| 200 | `{"result": "opened"/"duplicate"/"closed"/"ignored", "ticket": <номер или null>}` | событие обработано |
| 400 | `{"error": "bad_request"}` | тело, поле, важность, время или ссылка |
| 401 | `{"error": "unauthorized"}` | нет токена или хэш не совпал |
| 403 | `{"error": "forbidden"}` | адрес не разрешён или список пуст |
| 429 | `{"error": "rate_limited"}` + `Retry-After` | больше 60 запросов в минуту |
| 503 | `{"error": "unavailable"}` | интеграция выключена, токена нет, очередь или критичность не найдены |

### Текст заявки

- Тема: `[Zabbix] <host>: <trigger>`, `tickets.create` усекает до 255;
  полный триггер остаётся в `ZabbixEvent`.
- Первый элемент ленты: хост, триггер, важность, event id, время, ссылка
  (если есть). Метрик и описания нет.
- Очередь — из настроек; иначе отмеченная очередью единица с названием
  «Мониторинг» (сравнение без учёта регистра и `ё`/`е`); иначе 503.
- Заявитель — `zabbix@example.invalid` / «Zabbix», источник — «Zabbix».
- `previous` — последняя заявка по паре «host + trigger» среди событий
  `ZabbixEvent` с непустой заявкой, кроме текущей.

## Права, меню, cron

- Права **37** без изменений: `settings.portal` уже есть и выдано
  «Администратору портала» (36 прав у роли).
- Пункт меню «Настройки Zabbix» (`settings.portal`, order **69**, значок
  `icons/gear.html`) через точку `menu_items`; пунктов меню администратора
  **36 → 37**. Порядок 69 — свободный слот между «Статистикой поиска» (68) и
  «Безопасностью и политикой» (70); 68 занят.
- Cron **46 → 47**: `zabbix_retention`, очередь `maintenance`,
  `cron="30 4 * * *"` (07:30 МСК), `job_timeout=600`.
- `POINTS` **34** без изменений; виды уведомлений **66** без изменений;
  назначения `StoredFile` **11** без изменений.
- `INSTALLED_APPS`: `apps.integrations.zabbix` сразу после
  `apps.integrations.mail` (`backend/config/settings.py:56`).
- `backend/config/urls.py` — безусловное подключение маршрутов адаптера (без
  `apps.is_installed`), как у почтового адаптера; строки реестра модулей нет.

## Этапы

### Этап 1. Модели, настройки, миграции

- T-34001: приложение `apps.integrations.zabbix`, `INSTALLED_APPS`,
  `ZabbixConfig`, `zabbix 0001_initial` — модели, ограничения, индексы,
  данные установки `Source` и `Requester`; тесты моделей и миграций.
- T-34002: `services/settings.py` — одна строка, сохранение, очередь,
  канонизация адресов, выпуск/смена/отзыв токена, запрет включения без
  токена и адресов; тесты настроек и токена.
- T-34003: независимое ревью этапа 1.

### Этап 2. Webhook: авторизация, IP, лимиты, разбор

- T-34004: `views.events`, `urls.py`, подключение в `config/urls.py` —
  POST, JSON, bearer по SHA-256, IP/CIDR v4/v6, тело ≤ 64 КБ, 60/мин на
  пару «токен + IP», ответы 200/400/401/403/429/503.
- T-34005: разбор и проверка полей, важность, время, ссылка, `payload_hash`,
  причина отказа и `zabbix.event_rejected`; тесты валидации и ответов.
- T-34006: независимое ревью этапа 2.

### Этап 3. Канал заявки и жизненный цикл

- T-34007: канал `zabbix` в `tickets.CHANNELS` и `tickets.create`, очередь
  из настроек, источник и системный заявитель, тема и текст, критичность по
  важности, пропуск писем и оценки системному заявителю.
- T-34008: PROBLEM/повтор/RESOLVED/игнор, `previous` по паре «host + trigger»,
  `closing.close_system`, идемпотентность под конкуренцией, 503 без заявки.
- T-34009: журнал `zabbix.settings_changed`, `zabbix.event_opened`,
  `zabbix.event_closed`, `zabbix.event_duplicate`, `zabbix.event_rejected`,
  подписи `audit_labels`; без секретов и тела.
- T-34010: независимое ревью этапа 3.

### Этап 4. Страница, меню, cron, E2E, приёмка

- T-34011: `/settings/zabbix/` — форма, сохранение, токен, меню order 69,
  право `settings.portal`, шаблон и доступ 403.
- T-34012: `zabbix_retention` — удаление событий старше года, cron 47,
  `maintenance`, 600 с.
- T-34013: точные списки и точные тесты: права 37, меню 37, cron 47,
  `POINTS` 34, уведомления 66, `StoredFile` 11, `INSTALLED_APPS`.
- T-34014: E2E — настройка, выпуск токена, PROBLEM через HTTP, заявка в
  очереди, RESOLVED, повтор; 360 px.
- T-34015: отчёты ревью, `specs/034-zabbix/acceptance.md`, HANDOFF, полный
  прогон под замком.
- T-34016: независимое ревью приёмки.

## Проверки и точные списки

- Полный прогон — под замком `crm-work/slice034/test.lock`, через
  `systemd-run --user` с `TimeoutStartSec=43200`, `systemd-inhibit`, файлами
  `full.status`, `full.log`, `full.exit`.
- E2E — `crm-work/slice034/browser/run-t34.sh <browser>`; браузеры
  chromium/firefox/edge/yandex.
- Cron 46 → 47: обновить точные проверки в `backend/tests/test_collabs_deploy.py:100`,
  `test_feed_deploy.py:248`, `test_instructions_core_changes.py:120`,
  `test_instructions_deploy.py:188`, `test_kb_deploy.py:134`,
  `test_lists_deploy.py:169`, `test_messenger_deploy.py:340`,
  `test_notify_deploy.py:321`, `test_sd_deploy.py:424`,
  `test_tasks_core_changes.py:242`, `test_tasks_deploy.py:245`.
- Меню администратора 36 → 37: `test_collabs_deploy.py:58`,
  `test_instructions_deploy.py:214`, `test_lists_access.py:864`,
  `test_messenger_deploy.py:508`, `test_tasks_deploy.py:297`,
  `test_tasks_core_changes.py:301` и `:310` (32 → 33 без задач).
- Права 37, `POINTS` 34, уведомления 66, `StoredFile` 11 — без изменений, но
  сверить точными тестами: `test_collabs_deploy.py:94`,
  `test_notify_catalog.py:205`, `test_extensions.py:70`.
- `INSTALLED_APPS`: `apps.integrations.zabbix` сразу после
  `apps.integrations.mail` (`backend/config/settings.py:56`); тест хвоста
  приложений и отсутствия строки модуля.
- Новые тесты: `backend/tests/test_zabbix_models.py`,
  `test_zabbix_settings.py`, `test_zabbix_webhook.py`,
  `test_zabbix_validation.py`, `test_zabbix_tickets.py`,
  `test_zabbix_lifecycle.py`, `test_zabbix_audit.py`,
  `test_zabbix_pages.py`, `test_zabbix_retention.py`,
  `test_zabbix_deploy.py`; E2E — `backend/tests/e2e/test_t34_zabbix.py`.
- Стенд: миграция `zabbix 0001`; пересобрать `web`; worker `mail` — из-за
  `letters.send`; worker `maintenance` — из-за новой задачи cron; статика —
  после `build nginx`, если менялись стили страницы.

## Вне среза

Опрос API Zabbix, история, метрики, графики и описания триггеров;
автообнаружение хостов; подтверждения (ack), эскалации и окна обслуживания;
несколько очередей и правила маршрутизации; обратная запись в Zabbix; HMAC и
несколько одновременных токенов; отдельная страница или отчёт заявок Zabbix;
уведомления заявителю. Это границы SPEC-034 и ADR-0034, план их не расширяет.

## Откат

- Обратима `zabbix 0001_initial` (удаление таблиц и строки настроек) и
  регистрация маршрутов, меню, cron и `INSTALLED_APPS`.
- Перед откатом заявки источника «Zabbix» удаляются или получают другой
  источник: `Source` и `Requester` держатся `PROTECT`, и обратный шаг не
  удаляет их, пока на них есть заявки.
- Снятие задачи `zabbix_retention` возвращает cron 47 → 46; пункт меню и
  точные числа возвращаются к 36.
- Заявки других каналов, их лента, SLA, журнал и настройки прошлых срезов не
  переносятся и не теряются. Тело событий не хранилось, поэтому удалять
  персональные данные не требуется.
- Выключение интеграции (`enabled=False` или отзыв токена) сразу закрывает
  приём, не удаляя строки; заявки остаются в общем сервис-деске.
- Стенд не сбрасывается без решения владельца.