---
id: TASKS-031
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-031
основан_на: PLAN-031 sha256:a23b5131e16d2996ae8654b8a37f251ec506cb27a92a17a56f08381dacca23e8
подпись: Максим | 2026-12-06T21:20+03:00 | sha256:392f6be563cb274353a43c1ddd27e4d4860a9a27807a28a438866814f14c9d43
подпись: Максим | 2026-12-06T22:57+03:00 | sha256:392f6be563cb274353a43c1ddd27e4d4860a9a27807a28a438866814f14c9d43
---

# Задачи среза 031: диск и генератор документов

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны БД — под
замком `crm-work/slice031/test.lock`; долгие — `systemd-run --user`.
Сброс стенда — только по решению владельца. Секреты и ПДн в задачи не
попадают.

## Этап 1. Ядро диска: модели, хранилища, папки, файлы

- [ ] T-31001 [code] Приложение `apps.disk`: модели `Disk`, `DiskFolder`,
  `DiskFile`, `DiskVersion`, `DiskSettings`; миграция `disk 0001_initial`
  с CheckConstraint, частичными уникальными индексами, индексами
  `(disk, parent, deleted_at)`, `(disk, folder, deleted_at)`,
  `(file, -number)` и `(file)` при `state="pending"` — (FR-1149,
  FR-1150, FR-1153…FR-1156, NFR-841); `backend/tests/test_disk_models.py`.
- [ ] T-31034 [code] Миграция `core 0023_disk_documents`: права
  `disk.use`, `disk.manage`, `documents.use`, `documents.manage`,
  выдача «Сотруднику ИТ» и «Администратору портала», строки
  `PortalModule` `disk`/`documents`, `AlterField` назначений
  `StoredFile` — (FR-1161); тесты прав, модулей и назначений.
- [ ] T-31002 [code] Миграция `disk 0002_seed`: общий диск и `DiskSettings`
  (ссылки включены, предел 50, срок корзины 30); повторный запуск
  идемпотентен — (FR-1150, FR-1159); тест сида.
- [ ] T-31003 [code] `storages.py`: личный диск создаётся при первом
  открытии, общий из сида, групповой `get_or_create`; `can_read`,
  `can_write`, `can_manage` по виду хранилища; чужой личный диск — 404 —
  (FR-1149…FR-1152, NFR-837); `test_disk_access.py`.
- [ ] T-31004 [code] `folders.py` и `files.py`: создание папки,
  переименование, перемещение без цикла, загрузка, скачивание, удаление
  в корзину и восстановление; транзакции с `select_for_update` по
  `Disk`, частичная уникальность имён — (FR-1153, FR-1156, NFR-840,
  NFR-841); `test_disk_folders.py`, `test_disk_files.py`.
- [ ] T-31005 [code] Страницы `/disk/`, `/disk/folder/<id>/`,
  `/disk/file/<id>/`, `/disk/trash/`; пункт меню «Диск» (`disk.use`,
  order 6); шаблоны и CSS; 404 на чужой объект — (FR-1149…FR-1153,
  FR-1161, NFR-837).
- [ ] T-31006 [code] Назначение `disk` в `StoredFile.Purpose` и точка
  `file_purposes`; лимит 100 МБ; `pending`-версия не скачивается,
  `clean` активирует версию, `quarantine` оставляет признак; созданные
  сервером файлы пишутся сразу `CLEAN` — (FR-1154, NFR-839, NFR-842);
  `test_disk_files.py`.
- [ ] T-31030 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-031-stage1.md`.

## Этап 2. Версии, корзина, группы, ссылки, поиск, настройки

- [ ] T-31007 [code] `versions.py`: история, активация после антивируса,
  предел `disk.version_limit`, восстановление копией и удаление
  non-current версии; удаление `StoredFile` только после фиксации —
  (FR-1155, NFR-842); `test_disk_versions.py`.
- [ ] T-31008 [code] Корзина: восстановление на прежнее место или в корень,
  окончательное удаление с файлами тома, «Очистить корзину», задача
  `disk_purge_trash` (`maintenance`, `20 3 * * *`, `job_timeout=600`) —
  (FR-1156); `test_disk_trash.py`.
- [ ] T-31009 [code] Групповой диск: доступ участникам, архивная группа
  только чтение; точка `group_delete_guards` в `POINTS` и вызов в
  `groups.services.groups.delete`; отказ «Сначала очистите диск группы» —
  (FR-1152, NFR-837); `test_disk_groups.py`, правка тестов `groups`.
- [ ] T-31010 [code] Публичные ссылки: `crypto.new_link_code`,
  `token_hash` + `code_encrypted`, адрес `/d/#<токен>`, POST `/d/open/`
  на короткую анонимную сессию, `/d/view/`, скачивание, отзыв, счётчик,
  настройка `public_links_enabled`, rate limit, `no-store`,
  `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex` — (FR-1157,
  NFR-838); `test_disk_links.py`.
- [ ] T-31011 [code] Поиск по названиям и описаниям доступных файлов и
  папок через `search_providers`; выключенный модуль убирает группу;
  содержимое не читается — (FR-1158, NFR-843, NFR-844);
  `test_disk_search.py`.
- [ ] T-31012 [code] Настройки `/disk/settings/` и `settings.py`: границы
  1–1000 и 1–365, право `disk.manage`, журнал `disk.settings_changed` —
  (FR-1159, FR-1160); `test_disk_settings.py`.
- [ ] T-31031 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-031-stage2.md`.

## Этап 3. Генератор документов

- [ ] T-31013 [code] Приложение `apps.documents`: модели
  `DocumentTemplate`, `GeneratedDocument`, миграция, назначения
  `doc_template` и `doc_output`, точка `file_purposes`, права
  `documents.use`/`documents.manage`, меню «Документы» — (FR-1162,
  FR-1164, FR-1165); `test_documents_models.py`.
- [ ] T-31014 [code] `fields.py` — семь полей сотрудника; `templates.py` —
  загрузка `.docx`/`.xlsx` до 100 МБ, проверка zip и всех `${код}`,
  отказ со списком неизвестных, замена файла и активность — (FR-1162,
  FR-1163, FR-1167); `test_documents_templates.py`.
- [ ] T-31015 [code] `render.py`: docx через `zipfile` + `defusedxml`,
  абзацы, таблицы, колонтитулы, склейка разорванных полей; xlsx через
  `openpyxl`; дата `ДД.ММ.ГГГГ`, пустые значения; без частичного файла
  при ошибке — (FR-1163, NFR-845); `test_documents_render.py`.
- [ ] T-31016 [code] `documents.py` и страницы: активные шаблоны, создание
  для себя или любого (управление), список «Мои документы», скачивание,
  «Сохранить на Диск», запрет удаления шаблона с документами — (FR-1164…
  FR-1167); `test_documents_access.py`.
- [ ] T-31032 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-031-stage3.md`.

## Этап 4. Стенд, E2E, точные списки, приёмка

- [ ] T-31017 [code] Nginx: `client_max_body_size 105m` и
  `proxy_read_timeout 300s` для `^/disk/folder/<id>/upload/$`,
  `^/disk/file/<id>/upload-version/$` и `= /documents/templates/` в
  `deploy/nginx.conf` и `deploy/nginx.prod.conf`; обновить
  `test_deploy_files.py` — (NFR-839).
- [ ] T-31018 [code] Точные списки: права 31 → 35, cron 43 → 44,
  POINTS 33 → 34, меню администратора 32 → 34, `INSTALLED_APPS`,
  каталог уведомлений 66 без изменений; прогнать `test_permissions`,
  `test_org_permissions`, `test_extensions` — (FR-1161).
- [ ] T-31019 [code] E2E: личный диск и новая версия; групповой диск и
  корзина; публичная ссылка без входа; генерация docx и xlsx; 360 px —
  `backend/tests/e2e/test_t31_disk_documents.py`; команды стенда под
  `E2E_STAND=1`.
- [ ] T-31020 [docs] Отчёты ревью этапов 1–3, отчёт приёмки
  `specs/031-disk-documents/acceptance.md`, HANDOFF, точные списки;
  полный прогон под замком и браузеры — (все FR, NFR-845).
- [ ] T-31033 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-031.md`.

## Матрица FR → задача → тест

| FR | Задачи | Тест |
|---|---|---|
| FR-1149 | T-31001, T-31003, T-31005 | `test_disk_models.py`, `test_disk_access.py` |
| FR-1150 | T-31001, T-31002, T-31003 | `test_disk_models.py`, сид |
| FR-1151 | T-31003, T-31005 | `test_disk_access.py` |
| FR-1152 | T-31003, T-31009 | `test_disk_groups.py` |
| FR-1153 | T-31004, T-31005 | `test_disk_folders.py`, `test_disk_files.py` |
| FR-1154 | T-31004, T-31006 | `test_disk_files.py` |
| FR-1155 | T-31007 | `test_disk_versions.py` |
| FR-1156 | T-31004, T-31008 | `test_disk_trash.py` |
| FR-1157 | T-31010 | `test_disk_links.py` |
| FR-1158 | T-31011 | `test_disk_search.py` |
| FR-1159 | T-31002, T-31012 | `test_disk_settings.py` |
| FR-1160 | T-31012 | журнал, `test_disk_settings.py` |
| FR-1161 | T-31005, T-31018, T-31034 | тесты меню, модулей и прав |
| FR-1162 | T-31013, T-31014 | `test_documents_templates.py` |
| FR-1163 | T-31014, T-31015 | `test_documents_render.py` |
| FR-1164 | T-31013, T-31016 | `test_documents_access.py` |
| FR-1165 | T-31016 | `test_documents_access.py` |
| FR-1166 | T-31016 | `test_documents_access.py` |
| FR-1167 | T-31014, T-31016 | `test_documents_templates.py` |
| NFR-837 | T-31003, T-31009 | тесты доступа и 404 |
| NFR-838 | T-31010 | `test_disk_links.py` |
| NFR-839 | T-31006, T-31017 | границы 100 МБ, nginx |
| NFR-840 | T-31004 | тест числа запросов |
| NFR-841 | T-31001, T-31004 | уникальность, цикл, гонка |
| NFR-842 | T-31006, T-31007, T-31008 | очистка и удаление |
| NFR-843 | T-31011, T-31012 | журнал, поиск чужим |
| NFR-844 | T-31011 | поиск без чтения содержимого |
| NFR-845 | T-31015 | тест времени и размера |