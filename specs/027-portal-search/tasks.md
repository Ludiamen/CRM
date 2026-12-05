---
id: TASKS-027
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-027
основан_на: PLAN-027 sha256:44c9136c7863025e8b62830474fc86b313b44af256f1de05de3b66dfbedeb898
подпись: Максим | 2026-12-05T10:24+03:00 | sha256:70ea30a9e9801d6f3008027fa01584c35820099bc351ae081855eb308bd38d7a
---

# Задачи среза 027: портал и поиск

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общим замком `crm-work/slice027/test.lock` (flock), долгие —
`systemd-run --user` со статусом, логом и кодом выхода. Сброс стенда — только
по решению владельца. Секреты и ПДн в задачи и отчёты не попадают.

Ворота ревью этапов 1, 3, 4, 5, 6 пронумерованы в конце (T-27035…T-27039),
чтобы не переставлять номера исполняемых задач; стоят они в своих этапах.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml
--profile test run --rm -T test <файлы относительно backend/> -q`.
Список файлов собирается на хосте, а не подстановкой в контейнере. RED —
падение ожидаемого поведения, а не collection error.

## Этап 1. Модели, миграция, права, настройки, точки расширения

- [ ] T-27001 [code] `core 0022_portal_search`: `IPRule`, `PortalModule`,
  `Favorite`, `MenuSetting`, `CustomField`, `CustomFieldValue`, `QueryStat`,
  `PortalSettings.search_stats_days`; уникальности и индексы по плану —
  `backend/apps/core/models/portal.py` (новый) — (FR-1078, FR-1087,
  FR-1090, FR-1094, FR-1098); тест `tests/test_portal_models.py`.
- [ ] T-27002 [code] Сид прав `modules.manage`, `fields.manage` и выдача
  роли «Администратор портала»; идемпотентность — миграция
  `core 0022_portal_search` — (FR-1102); тест `tests/test_portal_models.py`.
- [ ] T-27003 [code] Сид реестра `PortalModule`: по строке на установленное
  приложение, системные `core/org/notify/search`, префиксы адресов —
  миграция этапа — (FR-1090…FR-1092); тест `tests/test_modules_registry.py`.
- [ ] T-27004 [code] Точки расширения `favorite_targets`,
  `custom_field_entities`, `POINTS` 31 → 33, dataclass-контракты —
  `backend/apps/core/extensions.py:18` — (FR-1079, FR-1094); тест
  `tests/test_extensions.py`.
- [ ] T-27005 [code] Службы `ip_rules`, `modules`, `favorites`,
  `menu_settings`, `custom_fields`, `search_stats` без страниц; кэш и сброс
  `iprules:v1`/`mods:v1` — `backend/apps/core/services/` — (FR-1078…FR-1101);
  тесты `tests/test_ip_rules.py`, `tests/test_modules.py`,
  `tests/test_favorites.py`, `tests/test_menu_settings.py`,
  `tests/test_custom_fields.py`, `tests/test_search_stats.py`.
- [ ] T-27006 [code] `e2e_reset_stand` чистит новые таблицы; точные списки
  `tests/test_extensions.py`, `tests/test_permissions.py`,
  `tests/test_shell.py`, `tests/test_tasks_deploy.py`,
  `tests/test_messenger_deploy.py`, `tests/test_feed_deploy.py` обновлены —
  (FR-1103); те же тесты развёртывания.
- [ ] T-27035 [review] Независимое ревью этапа 1 (другое семейство, не автор)
  — `docs/reviews/CODE-027-stage1.md`.

## Этап 2. Избранное и личное меню

- [ ] T-27007 [code] RED: служба избранного — добавление страницы и объекта,
  повтор идемпотентен, предел 200, чужая запись не видна — тест
  `tests/test_favorites.py` — (FR-1078, FR-1079, FR-1082).
- [ ] T-27008 [code] Цели `feed_post` (feed) и `task` (tasks) через
  `favorite_targets`; ядро не импортирует модули — тест
  `tests/test_favorites_boundaries.py` — (FR-1079).
- [ ] T-27009 [code] Страница `/me/favorites/`, удаление и «Очистить всё»,
  пустой список, «недоступно» для удалённого объекта — (FR-1080).
- [ ] T-27010 [code] Пункт «Избранное» order 5 и кнопка верхней панели
  «В избранное» с формой текущего пути — (FR-1081); тесты
  `tests/test_menu_settings.py`, `tests/test_shell.py`.
- [ ] T-27011 [code] RED: `MenuSetting` — скрытие, порядок, «Скрытые»,
  возврат по умолчанию, новый пункт в конце — тест
  `tests/test_menu_settings.py` — (FR-1083…FR-1086).
- [ ] T-27012 [code] Страница `/me/menu/`: SortableJS, кнопки «выше/ниже»,
  «Показать», подтверждение возврата, 360 px — (FR-1083…FR-1086).
- [ ] T-27013 [review] Независимое ревью этапа 2 (другое семейство, не автор)
  — `docs/reviews/CODE-027-stage2.md`.

## Этап 3. Стоп-лист IP

- [ ] T-27014 [code] RED: разбор IPv4/IPv6/CIDR, действующее правило,
  просроченное, дубликат, причина — тест `tests/test_ip_rules.py` —
  (FR-1087, FR-1089).
- [ ] T-27015 [code] `IPStopListMiddleware` сразу после `ClientIPMiddleware`
  (до сессий и `SessionGuardMiddleware`): 403 без оболочки и сессии до
  представления для анонимного и вошедшего, включая страницу входа и второй
  фактор; адрес из `request.client_ip`; кэш и сброс — (FR-1088); тесты
  `tests/test_ip_rules.py`.
- [ ] T-27016 [code] Страница `/settings/security/ip/`, добавление и
  удаление, предупреждение о своём адресе, журнал — (FR-1087, FR-1089);
  `tests/test_ip_rules.py`, `tests/test_permissions.py`.
- [ ] T-27017 [code] Cron `purge_ip_rules` (03:55), идемпотентность;
  автоматическая блокировка входа не затронута — (FR-1089);
  `tests/test_ip_rules.py`, `tests/test_portal_cron.py`.
- [ ] T-27036 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-027-stage3.md`.

## Этап 4. Включение и отключение модулей

- [ ] T-27018 [code] RED: реестр, системный модуль не переключается,
  выключение/включение, журнал — тест `tests/test_modules.py` —
  (FR-1090, FR-1092).
- [ ] T-27019 [code] `ModuleAccessMiddleware`: 404 по префиксам (точное
  совпадение или `startswith(префикс + "/")`), включая `servicedesk`,
  `knowledge`, `lists` — (FR-1091, FR-1092).
- [ ] T-27020 [code] Фильтр `extensions.registered` по состоянию модуля;
  меню, верхняя панель, поиск и уведомления скрываются; данные и cron живы
  — (FR-1091, FR-1093); тест `tests/test_modules_boundaries.py`.
- [ ] T-27021 [code] Страница `/settings/modules/` с состояниями и
  переключателями — (FR-1090); тесты `tests/test_modules.py`,
  `tests/test_shell.py`, 360 px в E2E.
- [ ] T-27037 [review] Независимое ревью этапа 4 —
  `docs/reviews/CODE-027-stage4.md`.

## Этап 5. Пользовательские поля

- [ ] T-27022 [code] RED: определения — шесть типов, код, выбор, предел 20,
  деактивация с данными, удаление без данных — тест
  `tests/test_custom_fields.py` — (FR-1094, FR-1097).
- [ ] T-27023 [code] Значения: проверка типов, обязательное, сохранение и
  чтение, уникальность; журнал задачи со значением, сотрудника — без —
  (FR-1095…FR-1097); `tests/test_custom_fields_values.py`.
- [ ] T-27024 [code] Сущность `employee` в `core`, форма карточки
  сотрудника (`accounts.manage`) — (FR-1096).
- [ ] T-27025 [code] Сущность `task` в `apps.tasks`: регистрация, карточка,
  форма сохранения в одной транзакции — (FR-1096);
  `tests/test_custom_fields_task.py`.
- [ ] T-27026 [code] Страница `/settings/fields/`, создание и правка,
  деактивация, журнал определений — (FR-1094); тесты
  `tests/test_custom_fields.py`, `tests/test_permissions.py`.
- [ ] T-27038 [review] Независимое ревью этапа 5 —
  `docs/reviews/CODE-027-stage5.md`.

## Этап 6. Статистика поиска

- [ ] T-27027 [code] RED: запись только на странице результатов;
  нормализация, 200 знаков, `count`/`zero_count`, ошибка не меняет ответ и
  не пишет фразу — тест `tests/test_search_stats.py` — (FR-1098, FR-1099).
- [ ] T-27028 [code] Отчёт `/settings/search-stats/`, фильтры, сортировка,
  CSV с защитой от формул, без ПДн — (FR-1100); тесты
  `tests/test_search_stats.py`, `tests/test_permissions.py`.
- [ ] T-27029 [code] `search_stats_days` на `/settings/portal/`, cron
  `purge_search_stats` (04:05), идемпотентность — (FR-1101);
  `tests/test_search_stats.py`, `tests/test_portal_cron.py`.
- [ ] T-27039 [review] Независимое ревью этапа 6 —
  `docs/reviews/CODE-027-stage6.md`.

## Этап 7. Браузеры, полный прогон, приёмка

- [ ] T-27030 [code] E2E: избранное, меню, стоп-лист, модуль,
  пользовательское поле задачи, отчёт поиска; 360 px —
  `backend/tests/e2e/test_t27_portal.py`, `test_t27_admin.py` — (FR-1104).
- [ ] T-27031 [code] `crm-work/slice027/browser/run-t27.sh <browser>`;
  прогон в Chromium, Firefox, Edge, Яндекс Браузере.
- [ ] T-27032 [code] Полный прогон backend под замком
  `crm-work/slice027/test.lock` через `systemd-run --user`; статус, лог,
  exit, разбор первичных логов — (FR-1106).
- [ ] T-27033 [docs] `specs/027-portal-search/acceptance.md`, HANDOFF,
  обновление точных списков после прогона — (FR-1103, FR-1106).
- [ ] T-27034 [review] Независимое ревью приёмки и отчёт
  `docs/reviews/ACCEPT-027.md`.

## Матрица FR → задача → тест

| FR | Задачи | Тест |
|---|---|---|
| FR-1078 | T-27001, T-27005, T-27007 | `test_favorites.py` |
| FR-1079 | T-27004, T-27008 | `test_favorites_boundaries.py` |
| FR-1080 | T-27009 | `test_favorites.py` |
| FR-1081 | T-27010 | `test_menu_settings.py` |
| FR-1082 | T-27007 | `test_favorites.py` |
| FR-1083…FR-1086 | T-27011, T-27012 | `test_menu_settings.py`, E2E |
| FR-1087 | T-27001, T-27014, T-27016 | `test_ip_rules.py` |
| FR-1088 | T-27015 | `test_ip_rules.py` |
| FR-1089 | T-27014, T-27016, T-27017 | `test_ip_rules.py` |
| FR-1090 | T-27003, T-27018, T-27021 | `test_modules.py` |
| FR-1091 | T-27019, T-27020 | `test_modules_boundaries.py` |
| FR-1092 | T-27003, T-27018, T-27019 | `test_modules.py` |
| FR-1093 | T-27018, T-27020 | `test_modules_boundaries.py` |
| FR-1094 | T-27001, T-27004, T-27022, T-27026 | `test_custom_fields.py` |
| FR-1095 | T-27023 | `test_custom_fields_values.py` |
| FR-1096 | T-27024, T-27025 | `test_custom_fields.py` (сотрудник), `test_custom_fields_task.py` (задача) |
| FR-1097 | T-27022, T-27023 | `test_custom_fields_values.py` |
| FR-1098 | T-27027 | `test_search_stats.py` |
| FR-1099 | T-27027 | `test_search_stats.py` |
| FR-1100 | T-27028 | `test_search_stats.py` |
| FR-1101 | T-27029 | `test_search_stats.py` |
| FR-1102 | T-27002 | `test_portal_models.py` |
| FR-1103 | T-27006, T-27033 | тесты точных списков |
| FR-1104 | T-27030, T-27031 | E2E |
| FR-1105 | T-27012, T-27021, T-27026, T-27030 | E2E, 360 px |
| FR-1106 | T-27019, T-27020, T-27032 | полный прогон |
| NFR-809 | T-27005, T-27015 | `test_ip_rules.py` (кэш, p95, 1 000 правил) |
| NFR-810 | T-27007, T-27011 | `test_favorites.py`, `test_menu_settings.py` (p95, 200 записей) |
| NFR-811 | T-27027 | `test_search_stats.py` (p95, ошибка не меняет ответ) |
| NFR-812 | T-27015, T-27018 | `test_ip_rules.py`, `test_modules.py` (действие со следующего запроса) |
| NFR-813 | T-27023, T-27025 | `test_custom_fields_values.py` (20 полей, один запрос) |
| NFR-814 | T-27028 | `test_search_stats.py` (нет ПДн, срок) |
| NFR-815 | T-27012, T-27021, T-27026, T-27030 | E2E, 360 px, клавиатура |
| NFR-816 | T-27001, T-27032 | `test_portal_models.py` (откат миграции) |