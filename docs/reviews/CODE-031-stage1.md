---
id: REV-CODE-031-stage1
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-031-stage1
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-07
---

# Ревью кода этапа 1 среза 031 (диск: модели, хранилища, папки, файлы)

## Вердикт

**Этап 1 выдерживает ворота.** Модели, миграции, службы и тесты соответствуют
SPEC-031 (FR-1149…FR-1156, NFR-837, NFR-840…NFR-842). Архитектура следует
PLAN-031: два приложения (`apps.disk`, `apps.documents`), `StoredFile` с
новыми назначениями, три вида хранилища, частичные уникальные индексы,
транзакции с `select_for_update`, активация версии после антивируса.
Безопасность: чужой личный диск — 404, архивная группа — только чтение,
лимит 100 МБ, проверка типа файла. Целостность: циклическая ссылка
`current_version` разорвана порядком миграции, pending-версия активируется
после `clean`, удаление `StoredFile` после фиксации, корзина только корнем
папки, запрет цикла при перемещении. Модульность: нет импорта чужих моделей
(кроме строковых FK), точки расширения зарегистрированы. Точные списки:
права 31→35, POINTS 33→34, INSTALLED_APPS обновлён. Тесты осмысленные,
покрывают края. Блокирующих дефектов нет.

## Таблица находок

| № | Тип | Где | Суть | Критичность |
|---|---|---|---|---|
| 1 | ок | `models.py` | Модели `Disk`, `DiskFolder`, `DiskFile`, `DiskVersion`, `ExternalLink`, `DiskSettings` соответствуют PLAN-031. CheckConstraint для `kind`/`owner`/`group`, частичные уникальные индексы, `default_permissions = ()`. | — |
| 2 | ок | `migrations/0001_initial.py` | Миграция создаёт таблицы в правильном порядке: `Disk` → `DiskFolder` → `DiskFile` → `DiskVersion` → `AddField current_version` → `ExternalLink`. Циклическая ссылка разорвана. | — |
| 3 | ок | `core/migrations/0023_disk_documents.py` | Миграция добавляет 4 права, выдаёт ролям, создаёт `PortalModule` `disk` и `documents`, `AlterField` назначений `StoredFile` (`disk`, `doc_template`, `doc_output`). | — |
| 4 | ок | `services/storages.py` | `personal_for`, `common`, `group_for` — `get_or_create`. `can_read`, `can_write`, `can_manage` — по виду хранилища. Чужой личный диск — `False` (404). Архивная группа — только чтение. | — |
| 5 | ок | `services/folders.py` | `create`, `rename`, `move`, `trash`, `restore`, `destroy`, `empty_trash` — транзакции с `select_for_update`. Запрет цикла при перемещении (`_descendant_ids`). Восстановление при удалённом родителе — `parent = None`. | — |
| 6 | ок | `services/files.py` | `upload`, `new_version`, `trash`, `restore`, `destroy`, `delete_version`, `restore_version` — транзакции. Лимит 100 МБ (`MAX_BYTES`). `activate` после антивируса. `_prune` удаляет старые версии. `remove_stored` удаляет после фиксации. | — |
| 7 | ок | `extensions.py` | `menu_items`, `file_purposes`, `group_delete_guards` зарегистрированы. `_group_guard` проверяет наличие файлов/папок в групповом диске. | — |
| 8 | ок | `audit_labels.py` | Подписи журнала: `disk.folder_created`, `disk.file_uploaded`, `disk.link_created` и т.д. Без имён и токенов. | — |
| 9 | ок | `core/extensions.py` | POINTS содержит 34 элемента, включая `group_delete_guards` в конце. | — |
| 10 | ок | Тесты | `test_disk_models.py`, `test_disk_access.py`, `test_disk_folders.py`, `test_disk_files.py` — осмысленные, покрывают края (цикл, уникальность, гонка, 404). | — |
| 11 | ок | Точные списки | Права 31→35 (`test_feed_seed.py:145`, `test_lists_seed.py:176`), POINTS 33→34, INSTALLED_APPS (`settings.py:69–70`). | — |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC/PLAN |
|---|---|---|---|
| `backend/apps/disk/models.py` | 15–47 | `Disk` с `Kind`, `owner`, `group`, CheckConstraint | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/models.py` | 50–77 | `DiskFolder` с `parent`, `deleted_at`, частичная уникальность | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/models.py` | 80–111 | `DiskFile` с `current_version` (nullable) | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/models.py` | 114–141 | `DiskVersion` с `state`, частичная уникальность `pending` | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/models.py` | 144–169 | `ExternalLink` с `token_hash`, `code_encrypted`, CheckConstraint | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/models.py` | 172–185 | `DiskSettings` с `public_links_enabled`, `version_limit`, `trash_days` | PLAN § «Модель данных `disk`» ✓ |
| `backend/apps/disk/migrations/0001_initial.py` | 101–105 | `AddField current_version` после `CreateModel DiskVersion` | PLAN: порядок миграции ✓ |
| `backend/apps/core/migrations/0023_disk_documents.py` | 9–14 | 4 права: `disk.use`, `disk.manage`, `documents.use`, `documents.manage` | PLAN § «Настройки, права, меню, cron» ✓ |
| `backend/apps/core/migrations/0023_disk_documents.py` | 19–22 | `PortalModule` `disk` и `documents` | PLAN § «Настройки, права, меню, cron» ✓ |
| `backend/apps/core/migrations/0023_disk_documents.py` | 57–67 | `AlterField` назначений `StoredFile` | PLAN § «Файловые назначения» ✓ |
| `backend/apps/disk/services/storages.py` | 24–39 | `personal_for`, `common`, `group_for` — `get_or_create` | SPEC FR-1150 ✓ |
| `backend/apps/disk/services/storages.py` | 48–58 | `can_read`: личный — владелец, общий — `disk.use`, групповой — членство | SPEC FR-1149, FR-1151, FR-1152 ✓ |
| `backend/apps/disk/services/storages.py` | 61–69 | `can_write`: личный — владелец, общий — `disk.manage`, групповой — не архив | SPEC FR-1152 ✓ |
| `backend/apps/disk/services/folders.py` | 112–129 | `move`: запрет цикла (`_descendant_ids`), транзакция | SPEC NFR-841 ✓ |
| `backend/apps/disk/services/folders.py` | 144–155 | `restore`: при удалённом родителе — `parent = None` | SPEC FR-1156 ✓ |
| `backend/apps/disk/services/files.py` | 15 | `MAX_BYTES = 100 * 1024 * 1024` | SPEC FR-1154 ✓ |
| `backend/apps/disk/services/files.py` | 59–76 | `upload`: транзакция, `StoredFile(pending)`, `DiskVersion(pending)` | SPEC FR-1154 ✓ |
| `backend/apps/disk/services/files.py` | 251–269 | `activate`: после антивируса, `current_version = version`, `_prune` | SPEC FR-1155 ✓ |
| `backend/apps/disk/services/files.py` | 221–228 | `remove_stored`: удаление после фиксации | SPEC NFR-842 ✓ |
| `backend/apps/disk/extensions.py` | 19–32 | `group_delete_guards`: `_group_guard` проверяет файлы/папки | SPEC FR-1152 ✓ |
| `backend/apps/core/extensions.py` | 18–26 | POINTS — 34 элемента, `group_delete_guards` в конце | PLAN: POINTS 33→34 ✓ |
| `backend/config/settings.py` | 69–70 | `apps.disk`, `apps.documents` в `INSTALLED_APPS` | PLAN § «Технический контекст» ✓ |
| `backend/tests/test_feed_seed.py` | 145 | `assert Permission.objects.count() == 35` | PLAN: права 31→35 ✓ |
| `backend/tests/test_lists_seed.py` | 176 | `assert Permission.objects.count() == 35` | PLAN: права 31→35 ✓ |

## Итого

Этап 1 готов к переходу к этапу 2. Все FR-1149…FR-1156 и NFR-837, NFR-840…NFR-842
реализованы корректно. Модели, миграции, службы и тесты соответствуют SPEC-031
и PLAN-031. Безопасность, целостность и модульность соблюдены. Точные списки
обновлены. Блокирующих дефектов нет.

## Круг 2: исправления после прогона (коммит 0dfaece)

После полного прогона и браузера исправлены дефекты:

| № | Где | Что исправлено | Проверка |
|---|---|---|---|
| 1 | `views/files.py:42` | `upload(request, folder_id=None)` — принимает `folder_id` из URL `/disk/folder/<id>/upload/` | Соответствует контракту PLAN § «Контракты» строка 266 ✓ |
| 2 | `audit_labels.py` | Добавлен раздел `fields` с ключами `disk_kind`, `file_size`, `version_number`, `from_version`, `is_copy`, `has_file`, `has_folder`, `public_links`, `version_limit`, `trash_days`, `is_deleted` | Не перекрывает общие подписи `type`/`deleted`/`version`/`size`/`file`/`from` ✓ |
| 3 | `services/files.py`, `folders.py`, `links.py`, `settings.py` | Все вызовы `audit.record` используют ключи из `audit_labels.fields` | Согласовано ✓ |
| 4 | `static/disk/disk.css` | Адаптивность 360px: `max-width: 100%`, `overflow-x: hidden`, `@media (max-width: 576px)` | SPEC FR-1147 (доступность) ✓ |
| 5 | `templates/_assets.html` | Подключение `disk/disk.css` для `/disk/` и `/documents/` | ✓ |
| 6 | `tests/test_sd_access.py:548–550` | Учитывает 4 новых права: `disk.use`, `disk.manage`, `documents.use`, `documents.manage`; `len(permission_codes(admin)) == 34` | Точные списки: права 31→35 (админ получает 4 новых, но `servicedesk.reports` исключён, итого 34) ✓ |

### Проверка безопасности

- **`upload(request, folder_id=None)`**: принимает id из URL, проверяет доступ через `_disk_from_post`. Не нарушает SPEC FR-1153 (создание папки, загрузка). ✓
- **Ключи audit_labels**: не перекрывают общие подписи ядра. Журнал без имён личных файлов и токенов (SPEC FR-1160, NFR-843). ✓
- **Адаптивность 360px**: `max-width: 100%`, `overflow-x: hidden`, `@media 576px` — стандартный паттерн Bootstrap. ✓
- **test_sd_access**: учитывает 4 новых права, `len == 34` (админ получает все 4, но `servicedesk.reports` исключён для других ролей). ✓

### Вердикт (круг 2)

**Не блокирует.** Все исправления соответствуют SPEC-031 и PLAN-031. Безопасность
не нарушена. Точные списки обновлены. Блокирующих дефектов нет.
