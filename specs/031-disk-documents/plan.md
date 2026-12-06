---
id: PLAN-031
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-031, ADR-0031, CONST
основан_на: SPEC-031 sha256:8907f40c23fb074beabc5f816ea020088aa36fe302812d8d2263f166ca5093b3
подпись: Максим | 2026-12-06T21:20+03:00 | sha256:a23b5131e16d2996ae8654b8a37f251ec506cb27a92a17a56f08381dacca23e8
подпись: Максим | 2026-12-06T22:57+03:00 | sha256:a23b5131e16d2996ae8654b8a37f251ec506cb27a92a17a56f08381dacca23e8
---

# План среза 031: диск и генератор документов

Срез добавляет два приложения: `apps.disk` — личный, общий и групповой
диск с папками, файлами, версиями, корзиной, публичными ссылками и
поиском; `apps.documents` — шаблоны `.docx`/`.xlsx`, поля сотрудника и
созданные документы. Файлы хранятся в существующем `StoredFile`, проверка
антивируса и выдача через `X-Accel-Redirect` переиспользуются. Новых
библиотек нет: `.docx` разбирается стандартным `zipfile` и `defusedxml`,
`.xlsx` — уже установленным `openpyxl`.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| стек-бэкенд | Django 5.2, PostgreSQL, RQ; новых пакетов нет | нет |
| стек-интерфейс | шаблоны Django, HTMX, Bootstrap; существующий JS | нет |
| модуль-приложение | `apps.disk` и `apps.documents`; ядро не импортирует их модели; связи — `StoredFile`, `file_purposes`, `search_providers`, `menu_items`, `group_delete_guards` | нет |
| настройка-без-кода | `DiskSettings` — строка данных; права, модули и cron — миграции данных | нет |
| аудит-изменений | журнал загрузки, удаления, восстановления, ссылок, шаблонов и документов; без содержимого и имён личных файлов | нет |
| пдн-152фз | чужой личный диск — 404; администратор не читает личные диски; имена и содержимое не уходят в журнал, поиск чужим и публичную страницу сверх выбранного объекта | нет |
| секреты-вне-кода | новых секретов нет; токен ссылки — данные, не конфиг | нет |
| секреты-в-url | токен публичной ссылки идёт во фрагменте адреса и приходит только телом POST; GET обменивает его на короткую анонимную сессию | нет |
| sql-только-параметры | ORM и `select_for_update`; рекурсивный обход папок — ORM/CTE с параметрами | нет |
| двухфакторная-авторизация | публичная ссылка не даёт входа; вход и второй фактор не меняются | нет |
| тест-на-требование | 19 FR и 9 NFR; у каждого FR — задача и тест; E2E в браузере | нет |
| эталон-не-копия | поведение по SRC-849…858, свои тексты, шаблоны и значки | нет |

## Технический контекст

- Существующая модель файла — `StoredFile` (`backend/apps/core/models/files.py:13`);
  назначения перечислены там же. Загрузка — `uploads.store`
  (`backend/apps/core/services/uploads.py:296`), итог антивируса — точка
  `file_purposes` (`backend/apps/core/tasks.py:47`), выдача —
  `file_response.download` (`backend/apps/core/services/file_response.py:27`).
- Группы: `Group`, `GroupMember`, роли и доступ —
  `backend/apps/groups/models.py:14`, `backend/apps/groups/models.py:55`,
  `backend/apps/groups/services/access.py:38`. Удаление —
  `backend/apps/groups/services/groups.py:188`; защитники вызываются после
  проверки задач.
- Меню и права — `backend/apps/core/services/permissions.py:135`; точка
  `search_providers` — `backend/apps/core/extensions.py:226`.
- Настройки портала — образец `backend/apps/core/services/security_settings.py:55`;
  страницы — `backend/apps/core/views/settings.py:29`.
- Cron — `backend/config/cron.py`; задачи `rq` регистрируются вызовом
  `register` в конце файла.
- Условные адреса — `backend/config/urls.py:14`; приложения добавляются
  в конец `INSTALLED_APPS` (`backend/config/settings.py:43`).
- Nginx: общий предел 6m, точечные 55m/25m — `deploy/nginx.conf:22`;
  `/protected/` — `deploy/nginx.conf:101`. Для 100 МБ нужны отдельные
  `location` на реальные адреса загрузки: `^/disk/folder/<id>/upload/$`,
  `^/disk/file/<id>/upload-version/$` и `= /documents/templates/`;
  GET-адреса страниц под эти лимиты не подпадают.
- Новые приложения: `backend/apps/disk/`, `backend/apps/documents/`.
  Новых библиотек нет.

## Модель данных `disk` (`disk 0001_initial`)

### `Disk`

| Поле | Тип | Правила |
|---|---|---|
| `kind` | `CharField(8)` | `personal`, `common`, `group` |
| `owner` | FK `User` PROTECT, null | только у личного |
| `group` | FK `groups.Group` CASCADE, null | только у группового |
| `created_at` | `DateTimeField` | — |

CheckConstraint: `personal` — `owner` заполнен, `group` пуст; `common` — оба
пусты; `group` — `group` заполнен, `owner` пуст. Частичные уникальные
индексы: один личный на сотрудника, один групповой на группу, один общий.
У всех моделей `default_permissions = ()`, как в ядре
(`backend/apps/core/models/files.py:45`); `related_name` задаются явно:
`folders`, `files`, `versions`, `links`.

### `DiskFolder`

| Поле | Тип | Правила |
|---|---|---|
| `disk` | FK `Disk` CASCADE | хранилище |
| `parent` | FK self CASCADE, null | корень — null |
| `name` | `CharField(200)` | 1–200 |
| `description` | `TextField(2000)` | необязательно |
| `created_by` | FK `User` PROTECT | автор |
| `created_at`, `updated_at` | `DateTimeField` | — |
| `deleted_at` | `DateTimeField(null)` | корзина |

Частичная уникальность живого имени в родителе без учёта регистра
(`Lower`); индексы `(disk, parent, deleted_at)`, `(disk, deleted_at)`.
Удаление папки помечает только её; вложенное скрыто через предка.

### `DiskFile`

| Поле | Тип | Правила |
|---|---|---|
| `disk` | FK `Disk` CASCADE | хранилище |
| `folder` | FK `DiskFolder` CASCADE, null | корень — null |
| `name` | `CharField(255)` | 1–255 |
| `description` | `TextField(2000)` | необязательно |
| `current_version` | FK `DiskVersion` SET_NULL, null | активная версия |
| `size` | `PositiveBigIntegerField` | из активной версии |
| `content_type` | `CharField(255)` | из активной версии |
| `created_by` | FK `User` PROTECT | автор |
| `created_at`, `updated_at` | `DateTimeField` | — |
| `deleted_at` | `DateTimeField(null)` | корзина |

Частичная уникальность живого имени в папке; индексы
`(disk, folder, deleted_at)`, `(disk, deleted_at)`.

### `DiskVersion`

| Поле | Тип | Правила |
|---|---|---|
| `file` | FK `DiskFile` CASCADE | файл |
| `stored_file` | FK `core.StoredFile` PROTECT | содержимое |
| `number` | `PositiveIntegerField` | 1, 2, … |
| `state` | `CharField(12)` | `pending`, `active`, `quarantined` |
| `size` | `PositiveBigIntegerField` | — |
| `content_type` | `CharField(255)` | — |
| `uploaded_by` | FK `User` PROTECT | автор |
| `created_at` | `DateTimeField` | — |

Уникальность `(file, number)`; частичная уникальность `(file)` при
`state="pending"`; индекс `(file, -number)`. В `current_version` попадает
только `active`. Циклическая ссылка `DiskFile.current_version` →
`DiskVersion` разрывается порядком миграции: таблица файла создаётся без
поля, затем таблица версии, затем `AddField`; в модели поле nullable.

### `ExternalLink`

| Поле | Тип | Правила |
|---|---|---|
| `disk` | FK `Disk` CASCADE | хранилище |
| `file` | FK `DiskFile` CASCADE, null | одна из целей |
| `folder` | FK `DiskFolder` CASCADE, null | одна из целей |
| `token_hash` | `CharField(64)` unique | SHA-256 |
| `code_encrypted` | `TextField` | для показа владельцу |
| `created_by` | FK `User` PROTECT | автор |
| `created_at` | `DateTimeField` | — |
| `revoked_at` | `DateTimeField(null)` | отзыв |
| `downloads` | `PositiveIntegerField` | счётчик |

CheckConstraint: ровно одна цель.

### `DiskSettings`

Одна строка: `public_links_enabled` (bool, по умолчанию true),
`version_limit` (1–1000, 50), `trash_days` (1–365, 30), `updated_at`.
Данные первой установки создаёт `disk 0002_seed` вместе с общим диском.

## Модель данных `documents` (`documents 0001_initial`)

### `DocumentTemplate`

| Поле | Тип | Правила |
|---|---|---|
| `title` | `CharField(200)` | 1–200 |
| `provider` | `CharField(16)` | `employee` |
| `file` | FK `core.StoredFile` PROTECT | шаблон |
| `active` | `BooleanField` | по умолчанию true |
| `created_by` | FK `User` PROTECT | автор |
| `created_at`, `updated_at` | `DateTimeField` | — |

### `GeneratedDocument`

| Поле | Тип | Правила |
|---|---|---|
| `template` | FK `DocumentTemplate` PROTECT | шаблон |
| `employee` | FK `User` PROTECT | чьи данные |
| `created_by` | FK `User` PROTECT | кто создал |
| `file` | FK `core.StoredFile` PROTECT | результат |
| `name` | `CharField(255)` | имя файла |
| `created_at` | `DateTimeField` | — |

Индексы `(created_by, -created_at)`, `(template, -created_at)`.

## Файловые назначения и проверка

- `StoredFile.Purpose` получает `disk`, `doc_template`, `doc_output`;
  миграция `core 0023` содержит `AlterField` для этого перечисления
  (choices не меняют таблицу, но состояние моделей должно совпасть).
- `apps.disk.extensions.file_purposes` и
  `apps.documents.extensions.file_purposes` регистрируют обработчики:
  `still_waiting` — состояние `pending`; `clean` — активировать версию или
  шаблон; `found` — карантин.
- Лимит 100 МБ на файл, шаблон и созданный документ; ровно 100 МБ
  принимается, 100 МБ + 1 байт отклоняется с ошибкой у поля.
- Проверка типа: `uploads.reject_reason` (исполняемые и архивы с паролем);
  для шаблонов дополнительно расширение `.docx`/`.xlsx` и zip-структура.
- Созданные сервером файлы (`GeneratedDocument`, копии на диск) пишутся
  сразу `CLEAN` в `attachments/<uuid>` без антивирусной очереди: это наш
  вывод, а не загруженный ввод. Загруженные шаблоны и файлы диска идут
  через очередь `files`.

## Службы `apps.disk`

- `storages.py`: `personal_for(user)`, `common()`, `group_for(group)`,
  `can_read(user, disk)`, `can_write(user, disk)`, `can_manage(user, disk)`.
  Личный диск создаётся `get_or_create` при первом открытии; общий — из
  данных установки; групповой — `get_or_create(group=...)`.
- `folders.py`: `create`, `rename`, `move`, `trash`, `restore`,
  `destroy`, `breadcrumbs`, `visible_folder(user, id)`. Перемещение
  запрещает цикл и чужие хранилища; всё — в транзакции с
  `select_for_update` по `Disk`.
- `files.py`: `upload`, `new_version`, `restore_version`,
  `delete_version`, `trash`, `restore`, `destroy`, `download_path`,
  `copy_stored`. Загрузка создаёт `StoredFile(pending)` и `DiskVersion`
  `pending`; `current_version` не меняется до итога антивируса.
- `versions.py`: `list_for`, `activate(stored)`, `quarantine(stored)`,
  `prune(file)` — oldest non-current versions, кроме текущей.
- `links.py`: `create`, `revoke`, `open_token(token, request)`,
  `current(request)`, `page_context`, `download`, `token_for_display`.
  Токен — `crypto.new_link_code()`; в базе hash и `crypto.encrypt`.
- `trash.py`: `purge(now)` — удаляет корзину старше `trash_days`.
- `search.py`: `search_providers` — файлы и папки по названию и описанию.
- `settings.py`: `get`, `update` с границами и журналом.
- `audit_labels.py`: `disk.file_uploaded`, `disk.file_deleted`,
  `disk.file_restored`, `disk.link_created`, `disk.link_revoked`,
  `disk.version_restored`, `disk.settings_changed`; без имён и токенов.

## Службы `apps.documents`

- `fields.py`: фиксированный реестр:
  `full_name` — «Полное имя», `position` — «Должность», `unit` —
  «Подразделение», `phone` — «Внутренний телефон», `email` — «Почта»,
  `hired_at` — «Дата приёма», `manager` — «Руководитель».
  `value_for(user, code)` возвращает строку; дата — `ДД.ММ.ГГГГ`,
  отсутствующее значение — пустая строка.
- `templates.py`: `validate(data, name)` — размер, тип, zip, известные
  коды; `create`, `replace`, `set_active`, `can_delete`.
- `render.py`: `docx_bytes(template, values)` — zip + `defusedxml`;
  `xlsx_bytes(template, values)` — `openpyxl`. Разрыв `${код}` по прогонам
  склеивается; при склейке форматирование первого прогона абзаца
  сохраняется, остальные текстовые прогоны очищаются.
- `documents.py`: `generate(template, employee, actor)`, `list_for`,
  `download_path`, `to_disk`, `store_generated`.
- `audit_labels.py`: `documents.template_saved`, `documents.generated`;
  без значений полей.

## Точка `group_delete_guards`

В `apps/core/extensions.py` в `POINTS` добавляется `group_delete_guards`
в конце. `groups.services.groups.delete` после проверки задач вызывает
каждую функцию точки; непустая строка — причина отказа `GroupError(
"group_has_disk", "group", message)`. `apps.disk.extensions` регистрирует
функцию, которая возвращает «Сначала очистите диск группы», если в
групповом диске есть живые файлы или папки. Архивная группа — чтение
без записи; восстановление группы возвращает запись.

## Контракты

| Метод и путь | Право | Что делает | FR |
|---|---|---|---|
| `GET /disk/` | `disk.use` | личный диск, создаёт при первом открытии | FR-1149, FR-1150 |
| `GET /disk/common/`, `/disk/groups/`, `/disk/group/<id>/` | `disk.use` | хранилища | FR-1149…FR-1151 |
| `GET /disk/folder/<id>/` | чтение | список папки | FR-1153 |
| `POST /disk/folder/create/` | запись | создать папку | FR-1153 |
| `POST /disk/folder/<id>/rename/`, `/move/`, `/delete/`, `/restore/` | запись | действия папки | FR-1153, FR-1156 |
| `POST /disk/folder/<id>/upload/` | запись | загрузить файл | FR-1153, FR-1154 |
| `GET /disk/file/<id>/`, `/download/` | чтение | карточка и скачивание | FR-1153, FR-1154 |
| `POST /disk/file/<id>/upload-version/` | запись | новая версия | FR-1155 |
| `GET /disk/file/<id>/versions/` | чтение | история | FR-1155 |
| `POST /disk/file/<id>/versions/<n>/restore/`, `/delete/` | запись | версии | FR-1155 |
| `POST /disk/file/<id>/delete/`, `/restore/` | запись | корзина | FR-1156 |
| `GET /disk/trash/` | чтение | корзина | FR-1156 |
| `POST /disk/trash/<kind>/<id>/restore/`, `/destroy/`; `/disk/trash/empty/` | запись | корзина | FR-1156 |
| `POST /disk/file/<id>/link/`, `/disk/folder/<id>/link/` | чтение | создать ссылку | FR-1157 |
| `POST /disk/links/<id>/revoke/` | чтение/управление | отозвать | FR-1157 |
| `GET /d/`, `POST /d/open/`, `GET /d/view/`, `GET /d/file/<id>/download/` | без входа | публичная ссылка | FR-1157, NFR-838 |
| `GET/POST /disk/settings/` | `disk.manage` | настройки | FR-1159 |
| `GET /documents/` | `documents.use` | активные шаблоны | FR-1162 |
| `GET/POST /documents/templates/`, `/<id>/` | `documents.manage` | шаблоны | FR-1162, FR-1167 |
| `POST /documents/templates/<id>/generate/` | `documents.use` | создать документ | FR-1164 |
| `GET /documents/mine/`, `/<id>/download/` | `documents.use` | мои документы | FR-1165 |
| `POST /documents/<id>/to-disk/` | `disk.use` | копия на диск | FR-1166 |

Все POST — с `{% csrf_token %}`; без входа — на вход; чужой объект — 404.
Публичные адреса `/d/` не требуют входа и не открывают портал.

## Настройки, права, меню, cron

- Миграция `core 0023_disk_documents`: права `disk.use`,
  `disk.manage`, `documents.use`, `documents.manage` (31 → 35);
  «Сотрудник ИТ» получает `disk.use` и `documents.use`,
  «Администратор портала» — все четыре; строки `PortalModule` `disk`
  (`/disk/`, `/d/`) и `documents` (`/documents/`).
- Меню: «Диск» (`disk.use`, order 6) и «Документы» (`documents.use`,
  order 6); администратор видит оба, пунктов меню 32 → 34.
- Cron: `disk_purge_trash` в очереди `maintenance`, `20 3 * * *`,
  `job_timeout=600`; cron 43 → 44.
- Точка `group_delete_guards`: POINTS 33 → 34.
- Каталог уведомлений не меняется (66); новых видов и ролей нет.

## Этапы

### Этап 1. Ядро диска: модели, хранилища, папки, файлы

- T-31001: `apps.disk`, модели `Disk`, `DiskFolder`, `DiskFile`,
  `DiskVersion`, `DiskSettings`, миграция `disk 0001_initial` с
  ограничениями и индексами; тесты моделей и ограничений.
- T-31034: `core 0023_disk_documents` — четыре права, выдача ролям,
  строки `PortalModule`, `AlterField` назначений `StoredFile`; тесты
  прав, модулей и расширения перечисления.
- T-31002: миграция `disk 0002_seed` — общий диск и настройки; тест
  идемпотентности.
- T-31003: `storages.py`, доступ по виду хранилища; тесты личного,
  общего и чужого диска.
- T-31004: `folders.py`, `files.py` — создание, переименование,
  перемещение, загрузка, скачивание, удаление в корзину и восстановление;
  тесты циклов, имён, блокировок.
- T-31005: страницы `/disk/`, `/disk/folder/...`, `/disk/file/...`, меню,
  `disk.use`; шаблоны и CSS.
- T-31006: `file_purposes` и лимит 100 МБ; тесты `pending`, `clean`,
  `quarantine`, границы размера.

### Этап 2. Версии, корзина, группы, ссылки, поиск, настройки

- T-31007: `versions.py` — история, активация после проверки, предел,
  восстановление и удаление версии; тесты.
- T-31008: корзина, очистка и `disk_purge_trash`; тесты срока и
  окончательного удаления.
- T-31009: групповой диск, архивная группа, `group_delete_guards`,
  правки `groups.delete`; тесты группы и защитника.
- T-31010: публичные ссылки с фрагментом и POST-обменом, сессия, отзыв,
  настройка, счётчик; тесты токена, отзыва, запрета, `no-store`.
- T-31011: поиск по названиям и описаниям; тесты доступа и выключенного
  модуля.
- T-31012: страница настроек и служба `settings.py`; права, границы,
  журнал.

### Этап 3. Генератор документов

- T-31013: `apps.documents`, модели, миграция, права, меню; тесты.
- T-31014: `fields.py`, `templates.py` — загрузка, тип, размер,
  известные коды; тесты.
- T-31015: `render.py` — docx и xlsx, разрывы, даты, пустые значения;
  тесты на образцах.
- T-31016: `documents.py`, страницы шаблонов и документов, скачивание,
  копия на диск; тесты прав и списка.

### Этап 4. Стенд, E2E, точные списки, приёмка

- T-31017: nginx `105m` для `^/disk/folder/<id>/upload/$`,
  `^/disk/file/<id>/upload-version/$` и `= /documents/templates/`,
  таймауты; правки обоих конфигов и `test_deploy_files`.
- T-31018: обновить точные тесты прав, меню, cron, POINTS,
  `INSTALLED_APPS`, каталога уведомлений и границ.
- T-31019: E2E — личный диск и версия; групповой диск и корзина;
  публичная ссылка без входа; генерация docx и xlsx; 360 px.
- T-31020: полный прогон, браузеры, отчёты ревью и приёмки, HANDOFF.

## Проверки и точные списки

- Полный прогон — под замком `crm-work/slice031/test.lock`, через
  `systemd-run --user` с `TimeoutStartSec=43200`, `systemd-inhibit`,
  файлами `full.status`, `full.log`, `full.exit`.
- E2E — `crm-work/slice031/browser/run-t31.sh <browser>`; браузеры
  chromium/firefox/edge/yandex.
- Права 31 → 35: `test_lists_seed.py:174,176`, `test_feed_seed.py:65,143,145`,
  `test_instructions_deploy.py:263`, `test_permissions`, `test_org_permissions`.
- Cron 43 → 44: `test_lists_deploy.py:169`.
- POINTS 33 → 34: `test_extensions.py` и support-константы.
- Меню администратора 32 → 34: `test_tasks_deploy.py:297`,
  `test_lists_access.py:864`, `test_tasks_core_changes.py:301`,
  `test_instructions_deploy.py:214`, `test_messenger_deploy.py:509`.
- Каталог уведомлений 66 без изменений.
- `INSTALLED_APPS`: `apps.disk`, `apps.documents` после `apps.calendar`;
  обновить точные хвосты в тестах срезов.
- Nginx: `client_max_body_size 105m` только в двух новых `location`;
  общий список размеров в тесте обновляется.
- Новые тесты: `test_disk_*` и `test_documents_*`; имена — по образцу
  существующих приложений.

## Откат

Миграции `disk` и `documents` удаляют только свои таблицы; назначения
`StoredFile` и записи файлов удаляются вместе с ними. Права, пункты меню,
строки `PortalModule`, задача cron и точка `group_delete_guards`
удаляются обратной миграцией. Сотрудники, группы, задачи, файлы других
модулей и настройки прошлых срезов не переносятся и не теряются.
Выключение модуля обратимо без миграции данных.