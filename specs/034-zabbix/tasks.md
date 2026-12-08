---
id: TASKS-034
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-034
основан_на: PLAN-034 sha256:0622844825f43635a41d4ff40b3db2c28a8fc02141fdd7533f7f5de9094f77ec
подпись: Максим | 2026-12-08T07:44+03:00 | sha256:a4a9bc780aaaec108459b431347f217a1dad477360b8f5f0a2073bfed572da2c
---

# Задачи среза 034: заявки из Zabbix (CAP-40)

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны с общей
базой — под замком `crm-work/slice034/test.lock`; долгие —
`systemd-run --user`. Сброс стенда — только по решению владельца. Токен,
тело события, ссылка с параметрами и персональные данные в задачи и отчёты
не попадают: в тексте только `***`.

**Порядок авторизации фиксирован:** 503 (выключено/не настроено) → 401
(токен) → 403 (адрес) → 429 (частота) → 400 (тело и поля) → обработка.
Ответы об ошибках — только `{"error": "код"}` без причины и подсказок.

## Этап 1. Модели, настройки, миграции

- [ ] T-34001 [code] Приложение `apps.integrations.zabbix`: `apps.py`
  (`ZabbixConfig`, регистрация `menu_items` и `audit_labels` в `ready()`),
  `models.py` (`ZabbixSettings` — `enabled`, `queue` FK `org.Unit` SET_NULL,
  `token_hash` 64 unique null, `allowed_ips` JSON, `updated_by`, `updated_at`;
  `ZabbixEvent` — `event_id` 128 unique, `state`, `host` 255, `trigger` 1000,
  `severity` 16, `occurred_at`, `ticket` FK SET_NULL, `result`, `payload_hash`
  64, `created_at`), ограничения `zabbix_event_state_chk` и
  `zabbix_event_result_chk`, индексы `(host, trigger, -occurred_at)` и
  `(created_at)`; `zabbix 0001_initial` с шагом данных: `Source`
  `system_code="zabbix"`, `Requester` `zabbix@example.invalid`/«Zabbix»,
  строка настроек `pk=1`; `apps.integrations.zabbix` сразу после
  `apps.integrations.mail` в `INSTALLED_APPS` — (FR-1201, FR-1205, FR-1212);
  `backend/tests/test_zabbix_models.py`.
- [ ] T-34002 [code] `services/settings.py`: `get` (строка `pk=1`),
  `update` (`enabled`, очередь, список адресов, `updated_by`), канонизация
  IPv4/IPv6 и CIDR через `ip_rules.parse_address` (одиночный адрес —
  `/32`/`/128`, дубликаты убираются), запрет включения без токена и непустого
  списка, проверка «узел отмечен очередью», `issue_token`/`rotate_token`
  (32 байта `secrets.token_urlsafe(32)`, в базе только SHA-256, открытое
  значение возвращается один раз), `revoke_token` (`token_hash=null`),
  `is_configured`, `queue_unit_id` (настройка → отмеченная очередь
  «Мониторинг») — (FR-1202, NFR-870, NFR-871);
  `backend/tests/test_zabbix_settings.py`.
- [ ] T-34003 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-034-stage1.md`.

## Этап 2. Webhook: авторизация, IP, лимиты, разбор

- [ ] T-34004 [code] `views.events`, `urls.py` и безусловное подключение в
  `backend/config/urls.py`: `POST /api/zabbix/events/`, `csrf_exempt`,
  `require_POST`, `Content-Type: application/json`; bearer-токен по
  SHA-256 (`crypto.link_token_hash`), адрес клиента `request.client_ip`,
  сверка с сетями списка (v4/v6, одиночные и CIDR), пустой список — 403;
  `CONTENT_LENGTH` ≤ 65 536 и перехват `RequestDataTooBig`; предел 60 в
  минуту на пару «токен + IP» через `cache.incr`, ключ
  `zabbix:rate:<hash8>:<ip>`, TTL 70 с, 429 с `Retry-After: 70`; ответы
  200/400/401/403/429/503 и `{"error": "код"}` — (FR-1201, FR-1203,
  NFR-867, NFR-868, NFR-869, NFR-871); `backend/tests/test_zabbix_webhook.py`.
- [ ] T-34005 [code] Разбор и проверка тела: объект JSON, обязательные
  `event_id` (1–128), `status` (`PROBLEM`/`RESOLVED`), `host` (1–255),
  `trigger` (1–1000), `severity`, `occurred_at` (ISO-8601 без смещения,
  московское время), необязательный `url` (только `http`/`https`, без логина
  и пароля, до 1000); карта важности `Disaster`/`High` → «Высокая»,
  `Average` → «Средняя», `Warning`/`Information`/`Info` → «Низкая», иное —
  400; неизвестные поля игнорируются; `payload_hash` — SHA-256 тела; запись
  `zabbix.event_rejected` с причиной `bad_request` и известным `event_id`,
  без тела и ссылки — (FR-1204, FR-1210, NFR-868, NFR-873);
  `backend/tests/test_zabbix_validation.py`.
- [ ] T-34006 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-034-stage2.md`.

## Этап 3. Канал заявки и жизненный цикл

- [ ] T-34007 [code] Канал `zabbix` в `tickets.CHANNELS` и `tickets.create`:
  `queue_id` учитывается и для неслужебного канала, источник по
  `system_code="zabbix"`, заявитель `zabbix@example.invalid`/«Zabbix»,
  тема `[Zabbix] <host>: <trigger>` (усечение до 255 общим
  `clean_subject`), текст первого элемента с хостом, триггером, важностью,
  event id, временем и ссылкой; критичность по важности; `previous` —
  последняя заявка по паре «host + trigger»; SLA, автораспределение, лента,
  поиск и журнал общие; `letters.send` не шлёт писем источнику `zabbix`,
  `rating.create_link` для него не создаётся — (FR-1206, FR-1210, NFR-873);
  `backend/tests/test_zabbix_tickets.py`.
- [ ] T-34008 [code] `services/events.ingest`: PROBLEM с новым `event_id` —
  `ZabbixEvent(state=problem, result=opened)` и заявка в одной транзакции;
  повтор того же `event_id` — `duplicate` без второй заявки; RESOLVED по
  известному `event_id` и открытой заявке — `closing.close_system(...,
  resolution="Восстановлено Zabbix")`, `state=resolved`, `result=closed`;
  RESOLVED без события и RESOLVED по закрытой заявке — `ignored`, строка не
  меняется; новый PROBLEM после закрытия — новая заявка и `previous`; 503
  `queue_missing` без строки и заявки; `closing.close_system` — без
  сотрудника и прав, `closed_by=None`, первый статус формы закрытия, цикл
  SLA `AUTOCLOSED`, без писем и оценки; идемпотентность под конкуренцией:
  уникальный `event_id`, проигравший получает `duplicate`, откат не оставляет
  частичных строк — (FR-1205, FR-1206, FR-1207, FR-1208, FR-1209, NFR-866,
  NFR-867); `backend/tests/test_zabbix_lifecycle.py`.
- [ ] T-34009 [code] Журнал `zabbix.settings_changed`, `zabbix.event_opened`,
  `zabbix.event_closed`, `zabbix.event_duplicate`, `zabbix.event_rejected` и
  подписи `audit_labels`; в записи время, event id, хост, номер заявки,
  причина и адрес; без токена, тела, подписи, ссылки с параметрами и ПДн;
  журнал только дописывается — (FR-1210, NFR-870, NFR-872, NFR-873);
  `backend/tests/test_zabbix_audit.py`.
- [ ] T-34010 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-034-stage3.md`.

## Этап 4. Страница, меню, cron, E2E, приёмка

- [ ] T-34011 [code] Страница `GET/POST /settings/zabbix/` с
  `require_permission("settings.portal")`: форма включённости, очереди
  (только отмеченные узлы или пусто), списка адресов, статуса токена;
  действия `save`, `issue`, `rotate`, `revoke`; токен показывается один раз
  и не повторяется при перезагрузке; ошибки формы при включении без токена
  или адресов; шаблон `backend/templates/settings/zabbix.html`; пункт меню
  «Настройки Zabbix» (`settings.portal`, order 69, `icons/gear.html`);
  без права — 403 и пункта нет — (FR-1201, FR-1202, NFR-870);
  `backend/tests/test_zabbix_pages.py`.
- [ ] T-34012 [code] `tasks.zabbix_retention`: удаление `ZabbixEvent` старше
  одного года по `created_at`, идемпотентно, без затрагивания заявок, ленты
  и журнала; регистрация в `backend/config/cron.py` — очередь `maintenance`,
  `cron="30 4 * * *"`, `name="zabbix_retention"`, `job_timeout=600`; cron
  46 → 47 — (FR-1211, NFR-874); `backend/tests/test_zabbix_retention.py`.
- [ ] T-34013 [code] Точные списки и точные тесты: права 37 без изменений,
  меню администратора 36 → 37, cron 46 → 47, `POINTS` 34, уведомления 66,
  `StoredFile` 11, `INSTALLED_APPS`; обновить прежние проверки cron в
  `test_collabs_deploy.py:100`, `test_feed_deploy.py:248`,
  `test_instructions_core_changes.py:120`, `test_instructions_deploy.py:188`,
  `test_kb_deploy.py:134`, `test_lists_deploy.py:169`,
  `test_messenger_deploy.py:340`, `test_notify_deploy.py:321`,
  `test_sd_deploy.py:424`, `test_tasks_core_changes.py:242`,
  `test_tasks_deploy.py:245`; меню — `test_collabs_deploy.py:58`,
  `test_instructions_deploy.py:214`, `test_lists_access.py:864`,
  `test_messenger_deploy.py:508`, `test_tasks_deploy.py:297`,
  `test_tasks_core_changes.py:301` и `:310` (32 → 33) — (FR-1212);
  `backend/tests/test_zabbix_deploy.py`.
- [ ] T-34014 [code] E2E: администратор открывает `/settings/zabbix/`,
  выбирает очередь, вписывает адрес, выпускает токен; PROBLEM уходит HTTP
  POST на `/api/zabbix/events/` и появляется заявка в очереди «Мониторинг»;
  RESOLVED закрывает её решением «Восстановлено Zabbix»; повтор даёт
  `duplicate`; запрос без токена — 401; 360 px — (все FR);
  `backend/tests/e2e/test_t34_zabbix.py`,
  `crm-work/slice034/browser/run-t34.sh`; команды стенда под `E2E_STAND=1`.
- [ ] T-34015 [docs] Отчёты ревью этапов 1–3, отчёт приёмки
  `specs/034-zabbix/acceptance.md`, HANDOFF, точные списки; полный прогон под
  замком `crm-work/slice034/test.lock`, браузеры
  chromium/firefox/edge/yandex — (все FR и NFR).
- [ ] T-34016 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-034.md`.

## Матрица FR → задача → тест

| FR | Задача | Тест |
|---|---|---|
| FR-1201 | T-34001, T-34004, T-34011 | `test_zabbix_models`, `test_zabbix_webhook`, `test_zabbix_pages` |
| FR-1202 | T-34002, T-34011 | `test_zabbix_settings`, `test_zabbix_pages` |
| FR-1203 | T-34004, T-34005 | `test_zabbix_webhook`, `test_zabbix_validation` |
| FR-1204 | T-34005 | `test_zabbix_validation` |
| FR-1205 | T-34001, T-34008 | `test_zabbix_models`, `test_zabbix_lifecycle` |
| FR-1206 | T-34007, T-34008 | `test_zabbix_tickets`, `test_zabbix_lifecycle` |
| FR-1207 | T-34008 | `test_zabbix_lifecycle` |
| FR-1208 | T-34008, T-34009 | `test_zabbix_lifecycle`, `test_zabbix_audit` |
| FR-1209 | T-34008 | `test_zabbix_lifecycle` |
| FR-1210 | T-34005, T-34007, T-34009 | `test_zabbix_validation`, `test_zabbix_tickets`, `test_zabbix_audit` |
| FR-1211 | T-34012 | `test_zabbix_retention` |
| FR-1212 | T-34001, T-34013 | `test_zabbix_models`, `test_zabbix_deploy` |

## Матрица NFR → задача → тест

| NFR | Задача | Тест |
|---|---|---|
| NFR-866 | T-34008 | `test_zabbix_lifecycle` |
| NFR-867 | T-34004, T-34014 | `test_zabbix_webhook`, `test_t34_zabbix` |
| NFR-868 | T-34004, T-34005 | `test_zabbix_webhook`, `test_zabbix_validation` |
| NFR-869 | T-34004 | `test_zabbix_webhook` |
| NFR-870 | T-34002, T-34009, T-34011 | `test_zabbix_settings`, `test_zabbix_audit`, `test_zabbix_pages` |
| NFR-871 | T-34002, T-34004 | `test_zabbix_settings`, `test_zabbix_webhook` |
| NFR-872 | T-34009 | `test_zabbix_audit` |
| NFR-873 | T-34007, T-34009 | `test_zabbix_tickets`, `test_zabbix_audit` |
| NFR-874 | T-34012 | `test_zabbix_retention` |