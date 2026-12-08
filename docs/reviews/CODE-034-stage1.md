---
id: REV-CODE-034-stage1
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-034-stage1 (T-34001, T-34002)
исполнитель: alibaba-token-plan/qwen3.8-flash
дата: 2026-12-08
---

# Ревью кода этапа 1 среза 034 «Zabbix»

## Вердикт

**Годен.** Код этапа 1 (T-34001, T-34002) соответствует утверждённым PLAN-034,
TASKS-034, SPEC-034 и ADR-0034. Модели `ZabbixSettings` и `ZabbixEvent` — поля,
длины, ограничения, индексы и `default_permissions = ()` точно по «Модели данных»
плана. Миграция `zabbix 0001_initial` зависит от `core 0025_collabs`,
`org 0004_reports_announcements`, `servicedesk 0008_ticket_priority_order`;
шаг данных создаёт `Source` (`system_code="zabbix"`, `order=50` — слот свободен),
системного заявителя `zabbix@example.invalid` / «Zabbix» (`origin="ticket"`) и
строку настроек `pk=1`. Обратный шаг не ломает заявки: `Source` и `Requester`
удаляются только при отсутствии ссылок. Настройки: канонизация IPv4/IPv6/CIDR
через `ip_rules.parse_address` (одиночный адрес — `/32`/`/128`, дубликаты убраны),
запрет включения без токена и адресов, проверка отметки очереди, токен — 32 байта
`secrets.token_urlsafe(32)`, в базе только SHA-256, открытое значение возвращается
один раз, в журнал не попадает. Пункт меню «Настройки Zabbix» (`settings.portal`,
order 69 — свободный слот между 68 и 70) и подписи `zabbix.*` зарегистрированы
точками расширения. Границы соблюдены: webhook, канал, страница, cron — нет;
`config/urls.py`, `config/cron.py`, `servicedesk` не тронуты. Прогон:
**52 passed за 121.26 s** (`test_zabbix_models`, `test_zabbix_settings`,
`test_extensions`, `test_permissions`, `test_deploy_files`), ослаблений нет.
Запрещённых слов (`bitrix`, `bx24`), секретов и маркеров `[НУЖНО УТОЧНИТЬ]` нет.

## Таблица находок

| № | Вид | Где | Суть | Рекомендация |
|---|-----|-----|------|--------------|
| 1 | ок | `zabbix/models.py:15–30` | `ZabbixSettings`: `enabled` (Boolean, default False), `queue` FK `org.Unit` SET_NULL null, `token_hash` 64 unique null, `allowed_ips` JSON default list, `updated_by` FK `core.User` PROTECT null, `updated_at` auto_now; `default_permissions = ()`. Одна строка `pk=1` без DB-ограничения — тот же паттерн, что `ServiceDeskSettings`/`NotifySettings`. | — |
| 2 | ок | `zabbix/models.py:33–54` | `ZabbixEvent`: `event_id` 128 unique, `state` 16 (`problem`/`resolved`), `host` 255, `trigger` 1000, `severity` 16, `occurred_at`, `ticket` FK SET_NULL null, `result` 16 (`opened`/`closed`), `payload_hash` 64, `created_at` default `now`; `default_permissions = ()`. Тело не хранится. | — |
| 3 | ок | `zabbix/models.py:60–68` | Ограничения `zabbix_event_state_chk` (22) и `zabbix_event_result_chk` (23); индексы `zabbix_event_lookup` (19) — `[host, trigger, -occurred_at]` и `zabbix_event_created` (20) — `[created_at]`. Имена ≤30 знаков, состав ровно по плану. | — |
| 4 | ок | `migrations/0001_initial.py:42–47` | Зависимости: `core 0025_collabs`, `org 0004_reports_announcements`, `servicedesk 0008_ticket_priority_order`, swappable `AUTH_USER_MODEL` — соответствуют плану и реально последним миграциям (проверено по файлам). | — |
| 5 | ок | `migrations/0001_initial.py:12–18` | Шаг данных: `Source` `name="Zabbix"`, `name_key="zabbix"`, `system_code="zabbix"` (≤16), `order=50` (у seeded-источников заняты 10–40, слот свободен); `Requester` `zabbix@example.invalid`/«Zabbix»/`origin="ticket"` (валидный выбор, подразделение пусто); `ZabbixSettings pk=1`, `enabled=False`. | — |
| 6 | ок | `migrations/0001_initial.py:21–35` | Обратный шаг: события и настройка удаляются; `Source` — только если на него нет заявок (`PROTECT` respected), `Requester` — только если нет ни `Ticket.requester`, ни `Ticket.requester_email`-ссылки. Заявки не ломаются. Оба пути покрыты тестами (`test_reverse_step_*`). | — |
| 7 | ок | `backend/config/settings.py:57` | Ровно одна добавленная строка: `apps.integrations.zabbix` сразу после `apps.integrations.mail`; других изменений нет (проверено `git diff`). | — |
| 8 | ок | `services/settings.py:51–74` | `parse_allowlist`: через `ip_rules.parse_address` (`ipaddress.ip_network(strict=False)` — одиночный адрес → `/32`/`/128`, сети каноничны), дубликаты убираются с сохранением порядка, splitting по `,`/`;`/переводу строки; неверный адрес — `ZabbixSettingsError("bad_ip")` с полем формы. NFR-871 выполнен. | — |
| 9 | ок | `services/settings.py:92–126` | `update`: `select_for_update` в транзакции; включение без токена — `token_required`, с пустым списком — `ips_required` (строка не меняется, проверено тестами); очередь — только отмеченная (`queues.is_queue`, иначе `not_queue`); before/after — дифф полей; `updated_by`/`updated_at` при изменении; журнал `zabbix.settings_changed`. | — |
| 10 | ок | `services/settings.py:129–175` | Токен: `crypto.new_link_code()` = `secrets.token_urlsafe(32)` (32 байта), в базе `crypto.link_token_hash` (SHA-256), открытое значение возвращается один раз; `issue` при существующем токене — `token_exists`; `rotate` гасит прежний сразу; `revoke` — `token_hash=None`, повторный отзыв безвреден. | — |
| 11 | ок | `services/settings.py:178–196` | `is_configured` — включённость + токен + непустой список. `queue_unit_id` — настройка (если узел ещё отмечен) → отмеченный узел «Мониторинг» через `structure.name_key` (регистр и `ё`/`е`) → `None`. | — |
| 12 | ок | NFR-870: токен вне журнала | `audit.record` получает только `token_present: bool` и канонические адреса; открытый токен и хэш в журнал/логи не пишутся ни в одной ветке. Тест проверяет отсутствие открытого значения в журнале и в `__dict__` строки. | — |
| 13 | ок | `zabbix/apps.py`, `extensions.py` | `ZabbixConfig(name="apps.integrations.zabbix", label="zabbix")` (конфликта лейбла нет), `ready()` → `register_all()` регистрирует `menu_items` и `audit_labels` — тот же паттерн, что `apps.collabs`. Пункт: «Настройки Zabbix», `/settings/zabbix/`, права `("settings.portal",)`, order **69** (68 занят «Статистикой поиска», 70 — «Безопасностью», 69 свободен во всех регистрациях), иконка `icons/gear.html` существует. | — |
| 14 | ок | `zabbix/audit_labels.py` | Подписи: 5 действий `zabbix.settings_changed/event_opened/event_closed/event_duplicate/event_rejected`, поля и типы объектов; токена/тела/ПДн в подписях нет. Новых точек расширения нет — `POINTS` остаётся 34 (подтверждено `test_extensions`). | — |
| 15 | ок | Границы этапа | В приложении нет `views.py`, `urls.py`, `tasks.py`, шаблонов; `config/urls.py`, `config/cron.py`, `apps/servicedesk` не изменены (`git diff` пуст). Этапы 2–4 не затронуты. | — |
| 16 | ок | Тесты | Прогон `docker compose … --profile test run --rm -T test tests/test_zabbix_models.py tests/test_zabbix_settings.py tests/test_extensions.py tests/test_permissions.py tests/test_deploy_files.py -q`: **52 passed за 121.26 s**. Модели проверяются поведением базы (`IntegrityError` на `state`/`result`), зависимости — через `MigrationLoader`, данные и обратный шаг — прявым вызовом `unseed`; канонизация, гейты включения, токен (SHA-256, однократность, rotate/revoke), `is_configured`, `queue_unit_id` — покрыты. `skip`/`xfail`/ослаблений нет. | — |
| 17 | ок | Секреты и запрещённые слова | Поиск `bitrix`/`bx24`, литеральных ключей, `[НУЖНО УТОЧНИТЬ]` по новым файлам — находок нет. В коде только `zabbix@example.invalid` (RFC-зарезервированный домен, не ПДн). | — |
| 18 | замечание | `models.py:67` | Индекс `[host, trigger, -occurred_at]` при максимально длинных многобайтных значениях (255+1000 знаков UTF-8 ≈ 5 КБ) превышает лимит строки btree (~2704 Б) — вставка такого события упала бы на уровне БД. Индекс предписан PLAN-034, код ему следует; на практике триггеры <500 знаков. | Оркестратору учесть на этапах 2–3: при жалобах — префиксный индекс или hash-колонка пары. Правка сейчас не требуется. |
| 19 | замечание | `tests/test_zabbix_models.py:20` | Неиспользуемый импорт `from tests import support` (в файле обращения только к `support_org`/`sd`/`model`). | Снять при следующем касании файла (этап 4); lint-гейта в проекте нет. |
| 20 | замечание | `services/settings.py:19` | Разделитель списка не включает пробел: «10.1.2.3 10.1.2.4» → `bad_ip`. Формат объясняет текст ошибки (`TEXTS["bad_ip"]`). | На этапе 4 показать формат в подсказке поля формы. |

## Что не проверялось и почему

- **`makemigrations --check`** — контейнер тестов не даёт `manage.py` вне прогонов;
  миграция сверена вручную с `Meta` моделей: операции, поля, `default=now`,
  ограничения и индексы совпадают (тот же приём, что CODE-033-stage1).
- **Webhook, разбор тела, лимиты** (T-34004/05), **канал заявки и жизненный цикл**
  (T-34007/08), **содержание журнальных записей** (T-34009) — этапы 2–3, кода нет.
- **Страница `/settings/zabbix/`, точные списки и точные тесты** (меню 36 → 37,
  cron 46 → 47, `INSTALLED_APPS`-хвост) — T-34011/13 этапа 4. Известное падение
  точных меню-тестов до этапа 4 — не блокер, вне объёма сверено только отсутствие
  роста прав/точек/уведомлений по зелёным `test_permissions`/`test_extensions`.
- **E2E и стенд** — этап 4; стенд не пересобирался (решение владельца).

## Итог

Вердикт: **Годен**. Блокеров нет. Замечания 18–20 — не блокирующие, для учёта
оркестратором на этапах 2–4.
