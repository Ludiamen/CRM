---
id: REV-CODE-027-stage6
вид: отчёт
статус: черновик
версия: 1
проверяет: 340533f
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# Независимое ревью: срез 027, этап 6 — статистика поиска

## Вердикт: ПРИНЯТ с замечаниями

Этап закрывает T-27027, T-27028, T-27029 и T-27039. Реализация соответствует
FR-1098…FR-1101 и NFR-811/814. Код обезличен, запись только на странице
результатов, ошибка не ломает поиск, срок хранения настраивается без кода.
Точные списки обновлены корректно (меню 31, cron 42).

Замечания не блокируют приёмку, но стоит добавить тесты на подсказки и гонку.

## Таблица проверок

| № | Требование | Статус | Комментарий |
|---|---|---|---|
| 1 | FR-1098: запись только на странице результатов | ✅ | `backend/apps/search/views.py:50-53` — вызов `search_stats.record` только в `results`, не в `popup`/`count`/`more` |
| 2 | FR-1098: подсказки «коротко/длинно» не пишут | ✅ | `if not parsed.hint and parsed.text:` — проверка на `parsed.hint` (`backend/apps/search/views.py:50`) |
| 3 | FR-1099: нормализация (края, пробелы, регистр, 200) | ✅ | `search_stats.normalize` (`backend/apps/core/services/search_stats.py:23-26`) |
| 4 | FR-1099: `count`/`zero_count`, `first_seen`/`last_seen` | ✅ | Модель `QueryStat` (`backend/apps/core/models/portal.py:133-148`) |
| 5 | FR-1099: атомарность и гонка | ✅ | `transaction.atomic()` + `get_or_create` + `F()` + retry на `IntegrityError` (`search_stats.py:36-55`) |
| 6 | FR-1099/NFR-811: ошибка не меняет ответ | ✅ | `record` вызывается после построения `groups`, перед `render_page`; исключения перехвачены (`views.py:50-56`) |
| 7 | FR-1099/NFR-811: ошибка не пишет фразу в журнал | ✅ | `log.error("search stat write failed: error=%s", type(exc).__name__)` — только класс исключения (`search_stats.py:55-57`) |
| 8 | FR-1099/NFR-814: нет сотрудника/IP/сессии | ✅ | Модель `QueryStat` не имеет полей `user`, `ip`, `session` (`portal.py:133-148`) |
| 9 | FR-1100: право `settings.portal` | ✅ | Декоратор `@require_permission("settings.portal")` (`backend/apps/core/views/search_stats.py:38`) |
| 10 | FR-1100: фильтры периода и «только без результата» | ✅ | Параметры `since`, `until`, `zero_only` в `report()` (`search_stats.py:60-71`) |
| 11 | FR-1100: сортировка из белого списка | ✅ | `ordering = {"count": ..., "last_seen": ...}`; неизвестный ключ → default (`search_stats.py:70-71`) |
| 12 | FR-1100: CSV `;`, BOM, Content-Type | ✅ | `delimiter=";"`, `"\ufeff" + output.getvalue()`, `text/csv; charset=utf-8` (`views/search_stats.py:42-46`) |
| 13 | FR-1100: защита от формул | ✅ | `_cell()` добавляет `'` перед `=`, `+`, `-`, `@`, `\t`, `\r` (`views/search_stats.py:16,24-26`) |
| 14 | FR-1100: XSS | ✅ | Django auto-escape для `{{ row.phrase }}` (`backend/templates/settings/search_stats.html:23`) |
| 15 | FR-1100: CSV без ПДн | ✅ | Тест проверяет отсутствие «Сотрудник» в CSV (`test_search_stats.py:78`) |
| 16 | FR-1101: срок 30–365, начальное 90 | ✅ | Валидация в `portal_settings.update()` (`portal_settings.py:71-78`); default в модели (`models/settings.py:44`) |
| 17 | FR-1101: страница настроек портала | ✅ | Поле в `backend/templates/settings/portal.html:25-28` |
| 18 | FR-1101: `purge_search_stats` использует настройку | ✅ | `PortalSettings.objects.get().search_stats_days` (`tasks.py:187`) |
| 19 | FR-1101: идемпотентность cron | ✅ | Тест `test_purge_is_idempotent` (`test_search_stats.py:38-45`) |
| 20 | FR-1101: журнал изменений настройки | ✅ | `audit.record("portal_settings.updated", ..., before/after include search_stats_days)` (`portal_settings.py:116-118`) |
| 21 | FR-1103: меню 31 | ✅ | Тесты обновлены: `test_instructions_deploy.py:214`, `test_messenger_deploy.py:507`, `test_tasks_core_changes.py:301,310`, `test_tasks_deploy.py:297` |
| 22 | FR-1103: cron 42 | ✅ | `grep -c 'register(' backend/config/cron.py` → 42 |
| 23 | NFR-814: тест приватности | ✅ | `test_query_not_stored_in_any_database_table` разрешает только `core_querystat` и проверяет отсутствие полей `user`/`ip`/`session` (`test_search_pages.py:728-732`) |
| 24 | Конституция: ПДн-152фз | ✅ | Статистика обезличена, нет связи с сотрудником |
| 25 | Конституция: настройка-без-кода | ✅ | Срок хранения — поле `PortalSettings`, не константа |
| 26 | Конституция: аудит-изменений | ✅ | Изменение `search_stats_days` журналируется |

## Замечания (не блокируют)

### 1. Нет теста на подсказки (FR-1098)

Тест `test_results_page_records_only_full_searches` проверяет, что `popup`,
`count`, `more` не увеличивают счётчик, но не проверяет явно, что запросы
с подсказкой «short» (< 2 знаков) или «long» (> 200 знаков) не пишутся.

Код корректен (`if not parsed.hint`), но тест не покрывает этот путь.

**Где добавить:** `backend/tests/test_search_stats.py` — запрос
`/search/?q=x` (короткий) и `/search/?q=я...я` (201 знак), проверка
отсутствия новой записи.

### 2. Нет теста на гонку (IntegrityError)

Ветвь `except IntegrityError` в `search_stats.record` (`search_stats.py:46-55`)
не покрыта тестом. Симуляция требует двух параллельных транзакций или мока.

**Где добавить:** `backend/tests/test_search_stats.py` — тест с моком
`get_or_create`, бросающим `IntegrityError`, проверка, что `update` вызван.

### 3. Нет теста на отсутствие фразы в журнале приложения (NFR-811)

Тест `test_query_not_in_application_log_marker_word` (`test_search_pages.py:747`)
проверяет отсутствие метки-слова в журнале при штатной работе, но не при
сбое записи. Стоит добавить тест с моком `QueryStat.objects`, бросающим
исключение, и проверкой, что `caplog` не содержит фразу.

### 4. Тест срока не проверяет журнал

`test_search_stats_days_setting_and_validation` (`test_search_stats.py:81-90`)
проверяет сохранение значения и валидацию границ, но docstring упоминает
«попадает в журнал», а утверждения на `AuditEvent` нет.

**Где добавить:** проверку `AuditEvent.objects.filter(action="portal_settings.updated")`
и наличие `search_stats_days` в `after`.

### 5. Отсутствует перевод строки в конце файлов

- `backend/apps/core/views/search_stats.py:53` — нет `\n` в конце
- `backend/templates/settings/search_stats.html:37` — нет `\n` в конце

Не влияет на работу, но нарушает POSIX и может вызвать предупреждения
инструментов. Мелкая правка.

## Покрытие FR и NFR

| FR/NFR | Тесты |
|---|---|
| FR-1098 | `test_results_page_records_only_full_searches` |
| FR-1099 | `test_normalize_and_record`, `test_results_page_records_only_full_searches` |
| FR-1100 | `test_stats_page_permission_filters_and_csv` |
| FR-1101 | `test_search_stats_days_setting_and_validation`, `test_purge_is_idempotent`, `test_purge_search_stats_uses_setting` |
| NFR-811 | Частично: `test_query_not_in_application_log_marker_word` (штатный путь) |
| NFR-814 | `test_query_not_stored_in_any_database_table` (обновлён) |

## Итог

Этап 6 реализован корректно и соответствует спецификации. Код обезличен,
запись только на странице результатов, ошибка изолирована, срок хранения
настраивается. Точные списки обновлены. Замечания — отсутствие тестов на
подсказки, гонку и журнал при сбое — не блокируют приёмку, но стоит закрыть
их до этапа 7 (браузеры и полный прогон).
