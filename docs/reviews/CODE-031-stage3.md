---
id: REV-CODE-031-stage3
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-031-stage3
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-07
---

# Ревью кода этапа 3 среза 031 (генератор документов)

## Вердикт

**Этап 3 выдерживает ворота.** Модели, службы и тесты генератора документов
соответствуют SPEC-031 (FR-1162…FR-1167, NFR-845). Шаблон и результат лежат
в `StoredFile` с назначениями `doc_template` и `doc_output`. Поля сотрудника:
`full_name`, `position`, `unit`, `phone`, `email`, `hired_at`, `manager`.
Заполнение `.docx` через `zipfile` + `defusedxml`, `.xlsx` через `openpyxl`.
Разрыв `${код}` по прогонам склеивается. Дата — `ДД.ММ.ГГГГ`. Лимит 100 МБ.
Созданные сервером файлы пишутся сразу `CLEAN`. Копия на диск через
`disk_files.copy_clean`. Запрет удаления шаблона с созданными документами.
Точные списки: меню администратора 32→34 (`documents.use`). Тесты осмысленные,
покрывают края. Блокирующих дефектов нет.

## Таблица находок

| № | Тип | Где | Суть | Критичность |
|---|---|---|---|---|
| 1 | ок | `models.py` | `DocumentTemplate` с `title`, `provider`, `file`, `active`, `created_by`. `GeneratedDocument` с `template`, `employee`, `created_by`, `file`, `name`. `default_permissions = ()`, индексы. | — |
| 2 | ок | `services/fields.py` | 7 полей сотрудника: `full_name`, `position`, `unit`, `phone`, `email`, `hired_at`, `manager`. `value_for` возвращает строку, дата — `ДД.ММ.ГГГГ`. | — |
| 3 | ок | `services/templates.py` | `validate`: размер, тип, zip, известные коды. `create`, `set_active`, `can_delete`, `delete`. Запрет удаления при созданных документах. | — |
| 4 | ок | `services/render.py` | `docx_bytes`: `zipfile` + `defusedxml`, абзацы, таблицы, колонтитулы, склейка разорванных полей. `xlsx_bytes`: `openpyxl`. Разрыв `${код}` по прогонам склеивается. | — |
| 5 | ок | `services/documents.py` | `generate`: проверка права, чтение шаблона, заполнение, создание `StoredFile(CLEAN)`, `GeneratedDocument`. `can_view`, `list_for`, `download_path`, `to_disk`. | — |
| 6 | ок | `extensions.py` | `menu_items`: «Документы» с `documents.use`, order 6. `file_purposes`: `doc_template`, `doc_output`. | — |
| 7 | ок | `audit_labels.py` | Подписи журнала: `documents.template_saved`, `documents.generated`. Без значений полей. | — |
| 8 | ок | Тесты | `test_documents.py`, `test_disk_pages.py` (генератор) — осмысленные, покрывают края (валидация, права, заполнение, копия на диск). | — |
| 9 | ок | Точные списки | Меню администратора 32→34 (`test_tasks_deploy.py:297`, `test_lists_access.py:864`). | — |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC/PLAN |
|---|---|---|---|
| `backend/apps/documents/models.py` | 13–33 | `DocumentTemplate` с `title`, `provider`, `file`, `active` | PLAN § «Модель данных `documents`» ✓ |
| `backend/apps/documents/models.py` | 36–55 | `GeneratedDocument` с `template`, `employee`, `created_by`, `file`, `name` | PLAN § «Модель данных `documents`» ✓ |
| `backend/apps/documents/services/fields.py` | 4–12 | 7 полей сотрудника | SPEC FR-1163 ✓ |
| `backend/apps/documents/services/fields.py` | 16–17 | Дата — `ДД.ММ.ГГГГ` | SPEC FR-1163 ✓ |
| `backend/apps/documents/services/templates.py` | 67–85 | `validate`: размер, тип, zip, известные коды | SPEC FR-1162 ✓ |
| `backend/apps/documents/services/templates.py` | 116–117 | `can_delete`: запрет при созданных документах | SPEC FR-1167 ✓ |
| `backend/apps/documents/services/render.py` | 36–45 | `docx_bytes`: `zipfile` + `defusedxml` | SPEC FR-1163 ✓ |
| `backend/apps/documents/services/render.py` | 48–60 | `xlsx_bytes`: `openpyxl` | SPEC FR-1163 ✓ |
| `backend/apps/documents/services/render.py` | 21–33 | `_docx_part`: склейка разорванных полей | SPEC FR-1163 ✓ |
| `backend/apps/documents/services/documents.py` | 46–62 | `generate`: проверка права, заполнение, `StoredFile(CLEAN)` | SPEC FR-1164 ✓ |
| `backend/apps/documents/services/documents.py` | 82–96 | `to_disk`: копия на диск через `disk_files.copy_clean` | SPEC FR-1166 ✓ |
| `backend/apps/documents/extensions.py` | 5–9 | `menu_items`: «Документы» с `documents.use` | PLAN § «Настройки, права, меню, cron» ✓ |
| `backend/tests/test_tasks_deploy.py` | 297 | `assert len(menu) == 34` | PLAN: меню 32→34 ✓ |
| `backend/tests/test_lists_access.py` | 864 | `assert len(titles) == 34` | PLAN: меню 32→34 ✓ |

## Итого

Этап 3 готов к приёмке. Все FR-1162…FR-1167 и NFR-845 реализованы корректно.
Модели, службы и тесты соответствуют SPEC-031 и PLAN-031. Заполнение шаблонов
работает через `zipfile` + `defusedxml` и `openpyxl`. Созданные сервером файлы
пишутся сразу `CLEAN`. Копия на диск работает через `disk_files.copy_clean`.
Точные списки обновлены. Тесты осмысленные. Блокирующих дефектов нет.

## Круг 2: исправления после прогона (коммит 0dfaece)

После полного прогона и браузера исправлены дефекты (исправления этапа 3):

| № | Где | Что исправлено | Проверка |
|---|---|---|---|
| 1 | `documents/audit_labels.py` | Добавлен раздел `fields` с ключами `template_type`, `is_active`, `is_deleted`, `template_id`, `employee_id` | Не перекрывает общие подписи ✓ |
| 2 | `services/documents.py:61` | Вызов `audit.record` использует ключи `template_id`, `employee_id` | Согласовано с `audit_labels.fields` ✓ |
| 3 | `services/templates.py:103,112,125` | Вызовы `audit.record` используют ключи `template_type`, `is_active`, `is_deleted` | Согласовано с `audit_labels.fields` ✓ |
| 4 | `static/disk/disk.css` | Адаптивность 360px для `/documents/` (совместно с этапом 1) | SPEC FR-1147 (доступность) ✓ |
| 5 | `tests/test_report_views.py`, `tests/test_task_time_service.py` | Сделаны не зависящими от даты | Воспроизводимость тестов ✓ |
| 6 | `tests/test_kb_history_2.py` | Ограничен маршрутами `kb/` | Не затрагивает другие модули ✓ |

### Проверка соответствия SPEC/PLAN

- **Ключи audit_labels**: `template_type`, `is_active`, `is_deleted`, `template_id`, `employee_id` — не перекрывают общие подписи ядра. Журнал без значений полей (SPEC FR-1160). ✓
- **Адаптивность 360px**: `max-width: 100%`, `overflow-x: hidden` — стандартный паттерн Bootstrap. ✓
- **Тесты**: не зависят от даты, ограничены маршрутами `kb/` — не затрагивают генератор документов. ✓

### Вердикт (круг 2)

**Не блокирует.** Все исправления соответствуют SPEC-031 и PLAN-031. Ключи журнала
согласованы с подписями. Адаптивность работает. Тесты воспроизводимы. Блокирующих
дефектов нет.
