---
id: ACCEPT-034
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-034, PLAN-034, TASKS-034
---

# Приёмка среза 034: заявки из Zabbix (CAP-40)

Решение владельца 2026-12-08: **принять срез 034**.

Этапы 1–3 приняты; этап 4 (страница, cron, точные
списки, E2E, документы) выполнен. E2E — 4/4 × 4 браузера; полный прогон
**6441 passed, 0 failed, 3 deselected**, 1:26:32. Независимое ревью приёмки —
`docs/reviews/ACCEPT-034.md` (T-34016).

## Что сделано

- Новое приложение `apps.integrations.zabbix` в `INSTALLED_APPS` сразу после
  `apps.integrations.mail`; маршруты подключены в `backend/config/urls.py`
  безусловно, как у почтового адаптера.
- Модели: `ZabbixSettings` (одна строка `pk=1`: включённость, очередь
  `org.Unit` `SET_NULL`, SHA-256 токена, список IPv4/IPv6/CIDR, кто и когда
  изменил) и `ZabbixEvent` (уникальный `event_id`, состояние, хост, триггер,
  важность, время события, заявка `SET_NULL`, результат, SHA-256 тела, время
  записи). Миграция `zabbix 0001_initial` с данными установки: `Source`
  `system_code="zabbix"`; системный `Requester` создаётся службой заявок при
  первом событии, чтобы не появляться в справочнике без заявок.
- Служба настроек: канонизация адресов через `ip_rules.parse_address`, запрет
  включения без токена и непустого списка, проверка «узел отмечен очередью»,
  выпуск/смена/отзыв токена (`secrets.token_urlsafe(32)`, в базе только
  SHA-256, открытое значение — один раз).
- Webhook `POST /api/zabbix/events/`: только POST и JSON, CSRF отключён,
  bearer-токен по SHA-256, список разрешённых сетей v4/v6, тело ≤ 64 КБ,
  предел 60 запросов/мин на пару «токен + IP» (`cache.incr`, `Retry-After`),
  фиксированный порядок 503 → 401 → 403 → 429 → 400 → обработка; ошибки —
  только `{"error": "код"}`.
- Канал `zabbix` в `tickets.CHANNELS`/`tickets.create`: заявитель и источник
  «Zabbix», тема `[Zabbix] <host>: <trigger>`, текст с хостом, триггером,
  важностью, event id, временем и ссылкой; критичность по важности; `previous`
  по паре «host + trigger»; SLA, распределение, лента, поиск и журнал общие;
  писем системному заявителю и ссылки оценки нет.
- Жизненный цикл: PROBLEM с новым `event_id` открывает заявку и пишет
  `zabbix.event_opened`; повтор — `duplicate` и `zabbix.event_duplicate`;
  RESOLVED закрывает связанную открытую заявку через `closing.close_system`
  с решением «Восстановлено Zabbix» (`closed_by=None`, цикл SLA `AUTOCLOSED`,
  без писем и оценки) и пишет `zabbix.event_closed`; RESOLVED без события или
  по закрытой заявке — `ignored`; без очереди — 503 `queue_missing` без строки
  и заявки. Строка события и заявка — одна транзакция, параллельный дубль
  получает `duplicate`.
- Страница `GET/POST /settings/zabbix/` с правом `settings.portal`: форма
  включённости, очередь (только отмеченные узлы), разрешённые адреса, статус
  токена; действия `save`, `issue`, `rotate`, `revoke`; токен показывается
  один раз; ошибки формы при включении без токена и с пустым списком.
  Шаблон `backend/templates/settings/zabbix.html`, пункт меню «Настройки
  Zabbix» (`settings.portal`, order 69, `icons/gear.html`).
- Ночная задача `zabbix_retention`: удаляет `ZabbixEvent` старше 365 дней по
  `created_at`, идемпотентно, не трогая заявки, ленту и журнал. Регистрация в
  `backend/config/cron.py`: очередь `maintenance`, `30 4 * * *`,
  `job_timeout=600`.

## Сценарии приёмки

1. **Администратор настраивает интеграцию.** Открывает «Настройки портала →
   Настройки Zabbix», выбирает очередь, вписывает адрес и выпускает токен;
   токен виден один раз, в базе только SHA-256; включение без токена или
   адресов отклоняется ошибкой формы.
2. **Авария открывает заявку.** PROBLEM с корректным токеном и адреса создаёт
   заявку в выбранной очереди (по умолчанию «Мониторинг»), критичность по
   важности, заявитель и источник «Zabbix»; сотрудник видит поля события.
3. **Повтор не создаёт вторую заявку.** Тот же `event_id` — `duplicate`, число
   заявок не меняется; параллельные дубли дают ровно одну.
4. **Восстановление закрывает заявку.** RESOLVED закрывает связанную заявку
   решением «Восстановлено Zabbix»; ручное закрытие не переоткрывается; новый
   PROBLEM создаёт новую заявку со ссылкой `previous`.
5. **Отказ в доступе.** Без токена — 401, чужой адрес — 403, неразрешённый
   адрес или пустой список — 403, битое тело или неизвестная важность — 400,
   больше 60 запросов в минуту — 429; причина не раскрывается.
6. **Узкий экран.** Страница настроек на 360 px без горизонтальной прокрутки.

## Точные списки

- Права: **37** без изменений (`settings.portal` уже было выдано
  «Администратору портала», у роли 36 прав).
- Пункты меню администратора: **36 → 37** — «Настройки Zabbix»
  (`/settings/zabbix/`, `settings.portal`, order 69, `icons/gear.html`).
- Задачи cron: **46 → 47** — `zabbix_retention` (`maintenance`,
  `30 4 * * *`, 600 с).
- Точки расширения: **34** без изменений.
- Виды уведомлений: **66** без изменений.
- Назначения `StoredFile`: **11** без изменений.
- `INSTALLED_APPS`: `apps.integrations.zabbix` сразу после
  `apps.integrations.mail`; строки реестра модулей `PortalModule` у интеграции
  нет.
- Маршруты: `POST /api/zabbix/events/` и `GET/POST /settings/zabbix/`.

## Покрытие требований

| Требование | Где проверено |
|---|---|
| FR-1201 | `test_zabbix_models`, `test_zabbix_webhook`, `test_zabbix_pages`, `test_zabbix_deploy` |
| FR-1202 | `test_zabbix_settings`, `test_zabbix_pages` |
| FR-1203 | `test_zabbix_webhook`, `test_zabbix_validation` |
| FR-1204 | `test_zabbix_validation`, `test_zabbix_deploy` (данные критичностей) |
| FR-1205 | `test_zabbix_models`, `test_zabbix_lifecycle` |
| FR-1206 | `test_zabbix_tickets`, `test_zabbix_lifecycle` |
| FR-1207 | `test_zabbix_lifecycle` |
| FR-1208 | `test_zabbix_lifecycle`, `test_zabbix_audit` |
| FR-1209 | `test_zabbix_lifecycle` |
| FR-1210 | `test_zabbix_validation`, `test_zabbix_tickets`, `test_zabbix_audit` |
| FR-1211 | `test_zabbix_retention`, `test_zabbix_deploy` |
| FR-1212 | `test_zabbix_models`, `test_zabbix_deploy` |
| NFR-866 | `test_zabbix_lifecycle` |
| NFR-867 | `test_zabbix_webhook`, E2E `test_t34_zabbix.py` |
| NFR-868 | `test_zabbix_webhook`, `test_zabbix_validation` |
| NFR-869 | `test_zabbix_webhook` |
| NFR-870 | `test_zabbix_settings`, `test_zabbix_audit`, `test_zabbix_pages`, E2E `test_t34_zabbix.py` |
| NFR-871 | `test_zabbix_settings`, `test_zabbix_webhook` |
| NFR-872 | `test_zabbix_audit` |
| NFR-873 | `test_zabbix_tickets`, `test_zabbix_audit` |
| NFR-874 | `test_zabbix_retention` |

## Точные тесты среза

Новые файлы backend:

```
tests/test_zabbix_models.py  tests/test_zabbix_settings.py  tests/test_zabbix_webhook.py
tests/test_zabbix_validation.py  tests/test_zabbix_tickets.py  tests/test_zabbix_lifecycle.py
tests/test_zabbix_audit.py  tests/test_zabbix_pages.py  tests/test_zabbix_retention.py
tests/test_zabbix_deploy.py
```

Целевой прогон этапа 4 (без полного прогона), файлы новых тестов и прежние
точные проверки:

```
tests/test_zabbix_pages.py tests/test_zabbix_retention.py tests/test_zabbix_deploy.py
tests/test_extensions.py tests/test_permissions.py tests/test_collabs_deploy.py
tests/test_sd_deploy.py tests/test_tasks_deploy.py tests/test_messenger_deploy.py
tests/test_instructions_deploy.py tests/test_lists_deploy.py tests/test_notify_deploy.py
tests/test_feed_deploy.py tests/test_kb_deploy.py tests/test_tasks_core_changes.py
tests/test_instructions_core_changes.py
```

**Результат 2026-12-08: 373 прошли, 0 упали** за 2:47 (включая все прежние
тесты Zabbix). Новые файлы: `test_zabbix_pages.py`, `test_zabbix_retention.py`,
`test_zabbix_deploy.py` — 21 прошёл, 0 упали.

Прежние точные проверки обновлены без ослабления — только числа:
cron 46 → 47 (`test_collabs_deploy`, `test_feed_deploy`,
`test_instructions_core_changes`, `test_instructions_deploy`,
`test_kb_deploy`, `test_lists_deploy`, `test_messenger_deploy`,
`test_notify_deploy`, `test_sd_deploy`, `test_tasks_core_changes`,
`test_tasks_deploy`); меню администратора 36 → 37 (`test_collabs_deploy`,
`test_instructions_deploy`, `test_lists_access`, `test_messenger_deploy`,
`test_tasks_deploy`, `test_tasks_core_changes` — 32 → 33 без задач).
`test_permissions` покрывает новые адреса `/settings/zabbix/`. Права 37,
`POINTS` 34, каталог уведомлений 66 и назначения `StoredFile` 11 остались
прежними.

## E2E

Файл `backend/tests/e2e/test_t34_zabbix.py`, четыре сценария:

1. администратор открывает `/settings/zabbix/`, выпускает токен, выбирает
   очередь, вписывает разрешённый адрес и включает интеграцию; после
   сохранения токен больше не показан;
2. PROBLEM уходит HTTP POST на `/api/zabbix/events/` и появляется заявка в
   выбранной очереди «Мониторинг»: заявитель и источник «Zabbix», критические
   поля события в карточке;
3. RESOLVED закрывает заявку решением «Восстановлено Zabbix»; повтор того же
   события — `duplicate` без второй заявки;
4. запрос без токена — 401 и заявки нет; страница настроек на 360 px без
   горизонтальной прокрутки.

Команда: `crm-work/slice034/browser/run-t34.sh <browser>`.
**Результат 2026-12-08: 4/4 в каждом браузере** — chromium, firefox, edge,
yandex. Первый запуск chromium упал на ожидании `203.0.113.10`: форма
канонизирует адрес в `/32`; тест исправлен на канонический вид.

## Полный прогон

Первый прогон 2026-12-08: **6431 прошли, 10 упали, 3 отобраны**, 1:25:27.
Причина — системный заявитель Zabbix, созданный миграцией, попадал в
справочник и ломал счётчики; плюс новые источник и пункт меню. Создание
заявителя убрано из миграции (создаётся при первом событии), точные тесты
источников и меню обновлены; целевой прогон — 117/117. Повторный полный
прогон: **6441 прошли, 0 упали, 3 отобраны**, 1:26:32
(`full.status=passed`, `full.exit=0`).

## Стенд

**Стенд обновлён 2026-12-08:** миграция `zabbix 0001` применена, образ
`crm-portal:local` пересобран, службы `migrate`, `web`, `web-heavy`,
`worker*`, `scheduler` и `standtools` пересозданы. Сброс стенда не выполнялся.

## Ограничения и backlog

- Вне среза: опрос API Zabbix, история, метрики, графики и описания триггеров;
  автообнаружение хостов; ack, эскалации и окна обслуживания; несколько
  очередей и правила маршрутизации; обратная запись в Zabbix; HMAC и несколько
  токенов; отдельная страница или отчёт заявок Zabbix; уведомления заявителю.
- Заявитель — системная запись без почтового ящика; письма на
  `zabbix@example.invalid` не отправляются (NFR-873).
- Тело события не хранится: только SHA-256, поэтому ночная очистка удаляет
  технические строки без отдельного удаления персональных данных.
- `specs/028-communication/**` не изменялся; токены, тела событий и ссылки с
  параметрами в отчётах — только `***`.