---
id: REV-CODE-027-stage1
вид: отчёт
статус: черновик
версия: 1
проверяет: 4340810
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# CODE-027, этап 1: независимая проверка

**Вердикт: годен с замечаниями**

Этап 1 среза 027 реализован корректно. Модели, миграция, права, реестр модулей,
шесть служб ядра и точки расширения соответствуют спеке и конституции. Ядро не
импортирует чужие модели; цели избранного и сущности полей подключены точками
расширения. Миграция идемпотентна, откат не трогает данные прошлых срезов.
Кэш `mods:v1`/`iprules:v1` сбрасывается `on_commit`; `e2e_reset_stand` чистит
новые паттерны и таблицы. Журнал не содержит ПДн сотрудника и секретов; ключи
`field:<code>` не попадают под `SECRET_FIELDS`. Точные списки обновлены:
прав 31, точек 33. Найденные замечания — низкого уровня, не блокируют приёмку.

## Находки

| № | Находка | Ссылка | Важность | Что исправить |
|---|---------|--------|----------|---------------|
| 1 | `save_values` проверяет `handler.exists(object_id)` до `transaction.atomic()` и без блокировки; между проверкой и `update_or_create` запись сущности могут удалить. Уникальный constraint `core_customvalue_unique` не даст сохранить значение «в никуда», но аудит `tasks.custom_changed` зафиксирует событие с `object_id` несуществующей записи. | `backend/apps/core/services/custom_fields.py:216-218` | низкая | Перенести `handler.exists` внутрь `transaction.atomic()` и добавить `select_for_update` на сущность (или хотя бы обернуть проверку и запись одной транзакцией с row-lock). |
| 2 | `favorites.listing()` вызывает `target.resolve(user, id)` по одному на каждую объект-запись; при 200 записях — до 200 отдельных запросов. NFR-810 требует ≤ 1 с при 200 записях. На этапе 1 цели (`feed_post`, `task`) ещё не зарегистрированы, поэтому тесты проходят, но на этапе 2 потребуется пакетное разрешение. | `backend/apps/core/services/favorites.py:79-85` | низкая | На этапе 2 добавить пакетный `resolve_many(user, [ids])` в контракт `FavoriteTarget` или группировать запросы по типу цели. |
| 3 | `_active_networks` делает два запроса к БД (без срока + не истёкшие), хотя достаточно одного с `Q(expires_at__isnull=True) \| Q(expires_at__gt=now)`. Кэш сглаживает разницу, но при холодном старте — лишняя round-trip. | `backend/apps/core/services/ip_rules.py:46-47` | низкая | Объединить в один запрос через `Q`. |
| 4 | `search_stats.record()` при гонке `IntegrityError` повторяет `update` вне `transaction.atomic()`; в теории возможно потерянное обновление счётчика при трёх и более параллельных записях одной фразы. Для обезличенного счётчика допустимо, но не идеально. | `backend/apps/core/services/search_stats.py:46-54` | низкая | Обернуть retry в `transaction.atomic()` или использовать `UPDATE … SET count = count + 1` с `ON CONFLICT` через `QueryStat.objects.update_or_create` + `F()`. |
| 5 | Файл `custom_entities.py` не оканчивается переводом строки (нарушение PEP 8 W292). | `backend/apps/core/custom_entities.py:17` | низкая | Добавить `\n` в конец файла. |
| 6 | Файл миграции `0022_portal_search.py` не оканчивается переводом строки. | `backend/apps/core/migrations/0022_portal_search.py:206` | низкая | Добавить `\n` в конец файла. |

## Проверка по пунктам чек-листа

### 1. Модели и миграция
- Все семь моделей (`IPRule`, `PortalModule`, `Favorite`, `MenuSetting`,
  `CustomField`, `CustomFieldValue`, `QueryStat`) и поле `PortalSettings.search_stats_days`
  созданы; `default_permissions = ()` у каждой — ✅
- Уникальности: `IPRule.address`, `QueryStat.phrase`, `(CustomField.entity, code)`,
  `(CustomFieldValue.field, object_type, object_id)`, `(Favorite.user, target_key)` — ✅
- Индексы: `core_iprule_expires`, `core_querystat_seen`, `core_customfield_lookup`,
  `core_customvalue_object`, `core_favorite_user_at` — ✅
- Миграция `0022_portal_search` полностью соответствует `portal.py` — ✅
- Сид прав и реестра на `get_or_create` — идемпотентен; повторный запуск не
  перезаписывает выключенный модуль — ✅
- `unseed` удаляет только права и модули среза, не трогая сотрудников, задачи,
  ленту и настройки прошлых срезов — ✅

### 2. `extensions.registered`
- Фильтр по `modules.function_enabled(func)` — ✅; функции ядра
  (`_module_code → None`) и системных модулей проходят всегда — ✅
- Во время `django.setup()` (`apps.ready` ложно) `disabled_codes()` возвращает
  `frozenset()` — все функции включены — ✅
- Ошибка чтения реестра (БД недоступна, миграция не прошла) — `frozenset()` — ✅
- Модуль определяется по `func.__module__`: `apps.feed.views → feed`,
  `tests.some_module → None` — ✅
- Системные точки (`notification_kinds`, `search_providers`) не ломаются — ✅

### 3. Службы ядра
- `modules`: `select_for_update` при переключении, кэш `mods:v1`,
  `on_commit(forget)`, системные коды не выключаются, журнал `module.toggled` — ✅
- `ip_rules`: кэш `iprules:v1`, `on_commit(forget)`, IPv4/IPv6/CIDR,
  просроченные фильтруются, `purge_expired` идемпотентен, журнал
  `ip_rule.created`/`ip_rule.deleted` — ✅
- `favorites`: `select_for_update` на пользователе, предел 200,
  идемпотентное добавление, «недоступно» без содержимого — ✅
- `menu_settings`: скрытие/порядок, новый пункт в конце, `reset` и `save([],[])`
  удаляют настройку — ✅
- `custom_fields`: типы, проверки, предел 20, маска сотрудника, значения задачи
  со значением в журнале — ✅
- `search_stats`: нормализация, 200 знаков, без ПДн, `purge` идемпотентен — ✅
- Ни одна служба не импортирует `apps.feed`, `apps.tasks` или другие чужие
  модели — ✅ (проверено `grep`)

### 4. IP-служба
- IPv4/IPv6/CIDR через `ipaddress.ip_network(strict=False)` — ✅
- Просроченные фильтруются в `_active_networks`; `purge_expired` удаляет — ✅
- Ошибки разбора: `matches` возвращает `False`, `_active_networks` пропускает
  битую строку с `log.warning` — ✅
- Кэш сбрасывается `on_commit` при создании, удалении и чистке — ✅
- Отдельный от `lockout`: свой кэш (`iprules:v1` vs `fail:*`/`lock:*`),
  своя таблица, нет пересечений — ✅

### 5. Пользовательские поля
- Проверки типов: текст (2000), число (`Decimal` + `isfinite`), дата
  (`fromisoformat`), bool, choice из списка — ✅
- Обязательность проверяется до сохранения — ✅
- Предел 20 активных полей на сущность — ✅
- Маскирование сотрудника: `«изменено»`/`«очищено»` без значения — ✅
- Значение задачи в журнале: `before/after` с кодом и значением — ✅
- Ключи журнала `field:<code>` не попадают под `SECRET_FIELDS` (в `SECRET_FIELDS`
  входят `"code"`, `"url"`, но не `"field:badge"` и т. п.) — ✅

### 6. Тесты
- `test_portal_models.py` — таблицы, умолчания, права 31, роль администратора,
  реестр модулей — ✅
- `test_modules_registry.py` — переключение, кэш, системные/неизвестные,
  фильтр `registered` — ✅
- `test_extensions.py` — POINTS = 33 — ✅
- `test_permissions.py` — 31 право, `modules.manage`/`fields.manage` у
  администратора — ✅
- `test_favorites.py` — страница, объект, повтор, предел, «недоступно» — ✅
- `test_ip_rules.py` — IPv4/IPv6/CIDR, просроченные, дубликат, `self_matches` — ✅
- `test_menu_settings.py` — скрытие, порядок, новый пункт, сброс — ✅
- `test_custom_fields.py` — типы, проверки, предел, деактивация, маска — ✅
- `test_search_stats.py` — нормализация, счётчик, отчёт, `purge` — ✅
- `test_messenger_deploy.py` — POINTS 33 — ✅
- `test_instructions_deploy.py` — Permission 31 — ✅
- Тесты не проходят случайно: каждый проверяет конкретное поведение с
  утверждениями на данные — ✅

### 7. Границы
- `grep from apps\.(feed|tasks)` в `backend/apps/core/` — 0 совпадений — ✅
- `e2e_reset_stand`: `COUNTER_PATTERNS` добавлены `mods:*` и `iprules:*`;
  `PortalSettings.search_stats_days=90`; новые таблицы (`core_*`) чистятся
  через `DATA_PREFIXES` и не входят в `KEEP_TABLES` — ✅
- Лишнего не сбрасывается: `KEEP_TABLES` не изменён, справочники Django
  не тронуты — ✅

### 8. Конституция
- «Аудит-изменений»: стоп-лист, модули, определения полей и значения задачи
  журналируются; журнал только через `audit.record` (INSERT) — ✅
- «ПДн-152фз»: статистика без сотрудника/IP/сессии; значения полей сотрудника
  без значения в журнале — ✅
- «Настройка-без-кода»: состояние модулей, правила стоп-листа, определения
  полей, срок хранения — данные; в коде только значения первой установки — ✅
- «Модуль-приложение»: ядро не импортирует чужие модели; цели и сущности —
  через точки расширения — ✅
