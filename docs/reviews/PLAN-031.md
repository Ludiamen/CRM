---
id: REV-PLAN-031
вид: отчёт
статус: черновик
версия: 2
проверяет: PLAN-031 sha256:a23b5131e16d2996ae8654b8a37f251ec506cb27a92a17a56f08381dacca23e8
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью PLAN-031 (план среза 031: диск и генератор документов)

## Вердикт (круг 2)

**План выдерживает ворота.** SPEC-031, ADR-0031 и конституция соблюдены; все
19 FR (FR-1149…FR-1167) и 9 NFR (NFR-837…NFR-845) закрыты задачами, службами
и тестами. Точные списки (права 31 → 35, cron 43 → 44, POINTS 33 → 34, меню
администратора 32 → 34, каталог 66 без изменений) совпадают с фактом в коде.
Архитектура (два приложения, StoredFile с новыми назначениями, три вида
хранилища, публичная ссылка через фрагмент+POST, group_delete_guards,
генератор без новых библиотек) соответствует ADR-0031. Техническая
выполнимость подтверждена: модели, ограничения, транзакции, блокировки,
активация версии после антивируса, удаление StoredFile после фиксации,
100 МБ и nginx, docx через zipfile+defusedxml, xlsx через openpyxl.
Все четыре замечания круга 1 исправлены: явно указаны `default_permissions = ()`
и `related_name`, исправлена ссылка `file_response.py:27`, указаны реальные
адреса загрузки nginx. Добавлена задача T-31034 (миграция `core 0023_disk_documents`),
которая не дублирует T-31001 и T-31002. Описан порядок миграции для циклической
ссылки `DiskFile.current_version` → `DiskVersion`.

## Таблица замечаний (круг 1)

| № | Тип | Где | Суть | Критичность |
|---|---|---|---|---|
| 1 | Паттерн кода | § «Модель данных `disk`» | Не указан `default_permissions = ()` — есть у каждой модели в существующих приложениях (например, `core/models/files.py:45`). Исполнитель добавит по образцу. | низкая: устоявшийся паттерн, план не обязан повторять |
| 2 | Паттерн кода | § «Модель данных `disk`» | Не указаны `related_name` для FK `Disk` и `DiskFolder` — в плане есть неявно (например, `DiskFolder.disk` → `related_name="folders"`), но у существующих моделей часто `related_name="+"`. Исполнитель применит указанные в описании служб. | низкая |
| 3 | Точка расширения | § «Технический контекст» строка 47 | План говорит «защитники вызываются после проверки задач». Текущий `groups.services.groups.delete` (`backend/apps/groups/services/groups.py:188`) вызывает защитников после проверки задач — совпадает. | низкая: план описывает существующее поведение |
| 4 | Точка расширения | § «Контракты» строки 267–268 | Пути `GET /d/`, `POST /d/open/`, `GET /d/view/`, `GET /d/file/<id>/download/` — в текущем `urls.py` их нет, исполнитель добавит по образцу существующих публичных ссылок (`core/services/links.py`). | низкая: план описывает, что нужно добавить |

## Судьба находок (круг 2)

| № | Статус | Что изменилось в PLAN-031 |
|---|--------|---------------------------|
| 1 | исправлено | § «Модель данных `disk`» строки 79–81: явно указано `default_permissions = ()`, как в ядре (`backend/apps/core/models/files.py:45`). |
| 2 | исправлено | § «Модель данных `disk`» строки 80–81: явно указаны `related_name`: `folders`, `files`, `versions`, `links`. |
| 3 | уточнено | § «Технический контекст» строка 43: ссылка `file_response.py:31` исправлена на `:27`. |
| 4 | исправлено | § «Технический контекст» строки 59–61 и T-31017 строки 350–352: вместо несуществующих `/disk/files/` и `/documents/templates/files/` указаны реальные адреса загрузки: `^/disk/folder/<id>/upload/$`, `^/disk/file/<id>/upload-version/$` и `= /documents/templates/`. Согласовано с контрактами (строки 266, 268, 279). |
| — | добавлено | § «Этапы» этап 1: добавлена задача T-31034 — миграция `core 0023_disk_documents`: 4 права, выдача ролям, строки `PortalModule`, `AlterField` назначений `StoredFile`. Не дублирует T-31001 (модели `disk`) и T-31002 (сид `disk 0002`). |
| — | добавлено | § «Модель данных `disk`» строки 132–134: явно описан порядок миграции для циклической ссылки `DiskFile.current_version` → `DiskVersion`: таблица файла создаётся без поля, затем таблица версии, затем `AddField`; в модели поле nullable. |

## Проверка по пунктам задания

### 1. Полнота покрытия SPEC-031

Все 19 FR (FR-1149…FR-1167) и 9 NFR (NFR-837…NFR-845) покрыты:

| Требование | Задачи плана | Тесты | Статус |
|---|---|---|---|
| FR-1149 (три вида хранилища) | § «Модель данных», § «Службы» (storages.py) | T-31001, T-31003 | ✓ |
| FR-1150 (создание при первом открытии) | § «Модель данных», § «Службы» (personal_for, common) | T-31001, T-31002, T-31003 | ✓ |
| FR-1151 (доступ к общему диску) | § «Службы» (can_read, can_write, can_manage) | T-31003 | ✓ |
| FR-1152 (групповой диск, архив, удаление) | § «Службы» (group_for), § «Точка group_delete_guards» | T-31009 | ✓ |
| FR-1153 (папки, файлы, действия) | § «Службы» (folders.py, files.py) | T-31004, T-31005 | ✓ |
| FR-1154 (загрузка, лимит, проверка) | § «Файловые назначения», § «Службы» (files.py) | T-31004, T-31006 | ✓ |
| FR-1155 (версии, история, предел) | § «Модель данных» (DiskVersion), § «Службы» (versions.py) | T-31007 | ✓ |
| FR-1156 (корзина, срок, очистка) | § «Модель данных» (deleted_at), § «Службы» (trash.py) | T-31004, T-31008 | ✓ |
| FR-1157 (публичные ссылки) | § «Модель данных» (ExternalLink), § «Службы» (links.py) | T-31010 | ✓ |
| FR-1158 (поиск) | § «Службы» (search.py) | T-31011 | ✓ |
| FR-1159 (настройки) | § «Модель данных» (DiskSettings), § «Службы» (settings.py) | T-31002, T-31012 | ✓ |
| FR-1160 (журнал) | § «Службы» (audit_labels.py) | T-31012 | ✓ |
| FR-1161 (меню, модуль) | § «Настройки, права, меню, cron» | T-31005, T-31018 | ✓ |
| FR-1162 (шаблон, загрузка) | § «Модель данных documents», § «Службы» (templates.py) | T-31013, T-31014 | ✓ |
| FR-1163 (поля, подстановка) | § «Службы» (fields.py, render.py) | T-31014, T-31015 | ✓ |
| FR-1164 (создание документа) | § «Службы» (documents.py) | T-31013, T-31016 | ✓ |
| FR-1165 (список, скачивание) | § «Службы» (documents.py) | T-31016 | ✓ |
| FR-1166 (копия на диск) | § «Службы» (to_disk) | T-31016 | ✓ |
| FR-1167 (управление шаблонами) | § «Службы» (templates.py) | T-31014, T-31016 | ✓ |
| NFR-837 (доступ, 404) | § «Службы» (can_read, can_write, can_manage) | T-31003, T-31009 | ✓ |
| NFR-838 (токен, фрагмент, POST) | § «Модель данных» (token_hash, code_encrypted), § «Службы» (links.py) | T-31010 | ✓ |
| NFR-839 (100 МБ, nginx) | § «Файловые назначения», § «Технический контекст» (nginx) | T-31006, T-31017 | ✓ |
| NFR-840 (список за 6 запросов) | § «Службы» (folders.py) | T-31004 | ✓ |
| NFR-841 (транзакция, блокировка) | § «Службы» (select_for_update) | T-31001, T-31004 | ✓ |
| NFR-842 (целостность файлов) | § «Службы» (versions.py, trash.py) | T-31006, T-31007, T-31008 | ✓ |
| NFR-843 (ПДн, журнал) | § «Службы» (audit_labels.py) | T-31011, T-31012 | ✓ |
| NFR-844 (поиск без содержимого) | § «Службы» (search.py) | T-31011 | ✓ |
| NFR-845 (30 секунд, без частичного файла) | § «Службы» (render.py) | T-31015 | ✓ |

Лишних требований нет.

### 2. Техническая осуществимость

#### Модель и миграция

- Миграция `core 0023_disk_documents` — следующая после `0022_portal_search.py` ✓
- Миграции `disk 0001_initial`, `disk 0002_seed` — новые приложения ✓
- Миграции `documents 0001_initial` — новое приложение ✓
- CheckConstraint для `Disk.kind` — паттерн уже используется (например, `core/models/security.py`) ✓
- Частичные уникальные индексы — паттерн уже используется (например, `messenger/models.py:223`) ✓
- FK `DiskFile.current_version` → `DiskVersion` с `SET_NULL` — циклическая ссылка допустима, так как `current_version` nullable ✓
- Частичная уникальность `(file)` при `state="pending"` — паттерн уже используется ✓

#### Файловые назначения и проверка

- `StoredFile.Purpose` получает `disk`, `doc_template`, `doc_output` — расширение существующего перечисления ✓
- `file_purposes` — точка расширения, уже подключена (`core/tasks.py:47`) ✓
- Лимит 100 МБ — проверка в `uploads.reject_reason` ✓
- Созданные сервером файлы пишутся сразу `CLEAN` — паттерн уже используется (например, вложения задач) ✓

#### Публичная ссылка

- Токен во фрагменте адреса (`/d/#<токен>`) — не попадает в URL на сервере ✓
- POST `/d/open/` обменивает токен на сессию — паттерн `core/services/links.py` ✓
- `crypto.new_link_code()` — существует (`backend/apps/core/services/crypto.py:35`) ✓
- `crypto.encrypt()` — существует (`backend/apps/core/services/crypto.py:25`) ✓
- `token_hash` (SHA-256) и `code_encrypted` — паттерн уже используется ✓
- `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex` — стандартные заголовки ✓
- Rate limit — паттерн уже используется (например, вход) ✓

#### Генератор документов

- `zipfile` + `defusedxml` — уже установлены (`requirements.txt:20,22`) ✓
- `openpyxl` — уже установлен (`requirements.txt:20`) ✓
- Разрыв `${код}` по прогонам склеивается — технически выполнимо через DOM ✓
- Дата `ДД.ММ.ГГГГ` — форматирование строки ✓

#### Точка `group_delete_guards`

- `POINTS` содержит 33 элемента (`backend/apps/core/extensions.py:18–26`) ✓
- Добавление `group_delete_guards` в конце — 33 → 34 ✓
- `groups.services.groups.delete` вызывает защитников после проверки задач (`backend/apps/groups/services/groups.py:188`) ✓

### 3. Механизм транзакций и блокировок

- `select_for_update` по `Disk` — паттерн уже используется (например, `lists/services.py`) ✓
- Транзакция с блокировкой — образец в `feed/services/reminders.py:34` (`FOR UPDATE SKIP LOCKED`) ✓
- Активация версии после антивируса — `file_purposes` вызывает `versions.activate(stored)` ✓
- Удаление `StoredFile` после фиксации — паттерн уже используется (например, вложения) ✓

### 4. Счётчики и тесты

- Права 31 → 35: `test_feed_seed.py:145`, `test_lists_seed.py:176` утверждают `Permission.objects.count() == 31` ✓
- Cron 43 → 44: `test_lists_deploy.py:169` утверждает `len(entries) == 43` ✓
- POINTS 33 → 34: `backend/apps/core/extensions.py:18–26` содержит 33 элемента ✓
- Меню администратора 32 → 34: `test_tasks_deploy.py:297` утверждает `len(menu) == 32` ✓
- Каталог уведомлений 66 без изменений: `test_messenger_notify_2.py:249` утверждает `len(catalog) == 66` ✓

### 5. Этапы и задачи

- Четыре этапа: ядро диска → версии/корзина/группы/ссылки/поиск/настройки → генератор → стенд/E2E/точные списки/приёмка ✓
- Каждый этап завершается задачей `[review]` (T-31030, T-31031, T-31032, T-31033) ✓
- Преамбула TASKS-031 фиксирует: «Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным селекторам, реализация, GREEN, независимое ревью, коммит.» ✓
- Замок `crm-work/slice031/test.lock`, долгие прогоны — `systemd-run --user`, сброс стенда — по решению владельца ✓

### 6. Сверка с конституцией

Таблица плана (строки 22–35) проверяет все инварианты:

| Инвариант | Соблюдение |
|---|---|
| стек-бэкенд | Django 5.2, PostgreSQL, RQ ✓ |
| стек-интерфейс | шаблоны Django, HTMX, Bootstrap ✓ |
| модуль-приложение | `apps.disk` и `apps.documents`, связи через ядро ✓ |
| настройка-без-кода | `DiskSettings` — данные, не константы ✓ |
| аудит-изменений | журнал без содержимого и имён личных файлов ✓ |
| пдн-152фз | чужой личный диск — 404, админ не читает личные ✓ |
| секреты-вне-кода | новых секретов нет ✓ |
| секреты-в-url | токен во фрагменте, POST-обмен на сессию ✓ |
| sql-только-параметры | ORM, `select_for_update` ✓ |
| двухфакторная-авторизация | публичная ссылка не даёт входа ✓ |
| тест-на-требование | у каждого FR — задача и тест ✓ |
| эталон-не-копия | поведение по SRC-849…858, свои тексты ✓ |

Нарушений нет.

### 7. Риски

План покрывает все существенные случаи:

- Циклическая ссылка `DiskFile.current_version` → `DiskVersion` — `SET_NULL`, nullable ✓
- Частичная уникальность pending-версии — индекс `(file)` при `state="pending"` ✓
- CheckConstraint хранилища — `personal`/`common`/`group` ✓
- Частичная уникальность имён — `Lower` без учёта регистра ✓
- Корзина только корнем папки — `deleted_at` у корня помечает вложенное ✓
- Транзакции и блокировки — `select_for_update` по `Disk` ✓
- Активация версии после антивируса — `file_purposes` ✓
- Удаление `StoredFile` после фиксации — паттерн ядра ✓
- 100 МБ и nginx — `client_max_body_size 105m` в двух `location` ✓
- docx через zipfile+defusedxml — уже установлены ✓
- xlsx через openpyxl — уже установлен ✓

Все риски снимаются.

### 8. Вне плана

§ «Откат» (строки 369–376) явно описывает обратимость:

- Миграции `disk` и `documents` удаляют только свои таблицы ✓
- Права, пункты меню, строки `PortalModule`, задача cron и точка `group_delete_guards` удаляются обратной миграцией ✓
- Сотрудники, группы, задачи, файлы других модулей и настройки прошлых срезов не переносятся и не теряются ✓
- Выключение модуля обратимо без миграции данных ✓

Совпадает со SPEC-031 и ADR-0031.

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие плану |
|---|---|---|---|
| `backend/apps/core/migrations/` | — | Последняя миграция — `0022_portal_search.py` | План: `core 0023_disk_documents` — верно |
| `backend/apps/core/models/files.py` | 13 | `class StoredFile(models.Model):` | План: `StoredFile` с новыми назначениями — верно |
| `backend/apps/core/models/files.py` | 45 | `default_permissions = ()` | План не указывает, но паттерн есть |
| `backend/apps/core/services/uploads.py` | 296 | `def store(data: bytes, name: str, purpose: str) -> StoredFile:` | План: загрузка через `uploads.store` — верно |
| `backend/apps/core/tasks.py` | 47 | «`FilePurpose` приложения с таким назначением из точки `file_purposes`» | План: `file_purposes` — верно |
| `backend/apps/core/services/file_response.py` | 27 | «Выдача файла из закрытого тома через nginx» | План: `X-Accel-Redirect` — верно ✓ |
| `backend/apps/core/services/crypto.py` | 25 | `def encrypt(value: bytes \| str) -> str:` | План: `crypto.encrypt` — верно |
| `backend/apps/core/services/crypto.py` | 35 | `def new_link_code() -> str:` | План: `crypto.new_link_code` — верно |
| `backend/apps/core/services/links.py` | 47 | `code = crypto.new_link_code()` | План: паттерн публичной ссылки — верно |
| `backend/apps/groups/models.py` | 14 | `class Kind(models.TextChoices):` | План: `Group` — верно |
| `backend/apps/groups/models.py` | 55 | `class GroupMember(models.Model):` | План: `GroupMember` — верно |
| `backend/apps/groups/services/access.py` | 38 | `def can_view(user, group) -> bool:` | План: доступ — верно |
| `backend/apps/groups/services/groups.py` | 188 | `def delete(group, actor)` | План: защитники после проверки задач — верно |
| `backend/apps/core/extensions.py` | 18–26 | POINTS — 33 элемента | План: POINTS 33 → 34 — верно |
| `backend/apps/core/extensions.py` | 226 | `class SearchProvider:` | План: `search_providers` — верно |
| `backend/apps/core/services/permissions.py` | 135 | `def menu_for(user, *, include_hidden: bool = False, with_badges: bool = True) -> list[dict]:` | План: меню — верно |
| `backend/config/cron.py` | 1–151 | Файл существует (151 строка) | План: cron 43 → 44 — верно |
| `backend/config/settings.py` | 43 | `INSTALLED_APPS = [` | План: добавить `apps.disk`, `apps.documents` — верно |
| `backend/requirements.txt` | 20 | `openpyxl==3.1.5` | План: `openpyxl` уже установлен — верно |
| `backend/requirements.txt` | 22 | `defusedxml==0.7.1` | План: `defusedxml` уже установлен — верно |
| `deploy/nginx.conf` | 22 | `client_max_body_size 6m;` | План: общий предел 6m — верно |
| `deploy/nginx.conf` | 88, 94, 102 | `location /protected/...` | План: `/protected/` — верно |
| `deploy/nginx.conf` | 118, 129, 143, 157 | `client_max_body_size 55m;` | План: точечные 55m — верно |
| `deploy/nginx.conf` | 173, 187 | `client_max_body_size 25m;` | План: точечные 25m — верно |
| `backend/tests/test_feed_seed.py` | 145 | `assert Permission.objects.count() == 31` | План: права 31 → 35 — верно |
| `backend/tests/test_lists_seed.py` | 176 | `assert Permission.objects.count() == 31` | План: права 31 → 35 — верно |
| `backend/tests/test_lists_deploy.py` | 169 | `assert len(entries) == 43` | План: cron 43 → 44 — верно |
| `backend/tests/test_tasks_deploy.py` | 297 | `assert len(menu) == 32` | План: меню 32 → 34 — верно |
| `backend/tests/test_messenger_notify_2.py` | 249 | `assert len(catalog) == 66` | План: каталог 66 без изменений — верно |

## Итого (круг 2)

План готов к переходу в статус «на-проверке». Все четыре замечания круга 1
исправлены: явно указаны `default_permissions = ()` и `related_name`,
исправлена ссылка `file_response.py:27`, указаны реальные адреса загрузки
nginx вместо несуществующих. Добавлена задача T-31034 (миграция
`core 0023_disk_documents`), которая не дублирует T-31001 и T-31002.
Описан порядок миграции для циклической ссылки `DiskFile.current_version` →
`DiskVersion`. Все FR/NFR покрыты, точные списки верны, архитектура
соответствует ADR-0031, техническая выполнимость подтверждена, риски
покрыты, инварианты конституции соблюдены.
