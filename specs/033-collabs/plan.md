---
id: PLAN-033
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-033, ADR-0033, CONST
основан_на: SPEC-033 sha256:4ed6453129b3a18893390e47cf5d8cd24da0a4f660bd752de37f7e387d15de54
подпись: Максим | 2026-12-07T21:02+03:00 | sha256:8136eb3c5e58bc8fb21e9f55150cd81152e39f63a96861fa9393c0853e68140e
---

# План среза 033: коллабы с внешними гостями

Срез добавляет `apps.collabs`: коллабу с владельцем, участниками и
приглашениями, внешнего гостя как `core.User(kind=guest)` с отдельным входом
без TOTP, изоляцию гостя на сервере и связку с существующими чатом, задачами и
диском. Чат коллабы — `Chat(kind=group)` с синхронным составом, задача —
`Task.collab`, диск — `Disk(kind=collab)` с `Disk.collab`. Новых библиотек,
cron, видов уведомлений и точек расширения нет. Секреты — только `***`.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| стек-бэкенд | Django 5.2, PostgreSQL, RQ, Channels; новых пакетов нет | нет |
| стек-интерфейс | шаблоны Django, HTMX, Bootstrap, существующий JS | нет |
| модуль-приложение | новый `apps.collabs`; чат, задачи и диск подключаются службами и необязательными связями, а не копируются; ядро не импортирует модели коллабы | нет |
| настройка-без-кода | права, пункт меню, модуль и префиксы — миграции данных; название, описание, состав и роли — данные | нет |
| аудит-изменений | жизненный цикл коллабы, роли, приглашение, принятие, исключение, удаление и вход гостя журналируются; без кода, пароля и текста переписки | нет |
| секреты-вне-кода | код приглашения генерируется, в базе хэш и Fernet-копия; в репозиторий не попадает | нет |
| секреты-в-url | код приглашения только во фрагменте адреса и теле POST; в журнал, `Referer` и очередь не попадает | нет |
| sql-только-параметры | ORM и `select_for_update`; списки и фильтры — параметрами | нет |
| пдн-152фз | у гостя только имя и почта; почта не уходит в поиск, справочник и уведомления другим; при удалении приглашения и запись гостя обезличиваются, сообщения остаются с подписью «Гость» | нет |
| двухфакторная-авторизация | у сотрудников вход, TOTP и ограниченная сессия не меняются; **осознанное исключение для гостей** (ADR-0033 п. 5) компенсируется NFR-859 | исключение для гостей, утверждено владельцем |
| тест-на-требование | 14 FR и 9 NFR; у каждого FR — задача и тест; приёмка в браузере | нет |
| эталон-не-копия | поведение по SRC-868…SRC-875, свои тексты, шаблоны и значки | нет |

## Технический контекст

- `core.User` — сотрудник: уникальная почта, состояния `invited/active/blocked/dismissed`,
  роли и 2FA (`backend/apps/core/models/accounts.py:28-70`); активация —
  профиль → пароль → TOTP → коды (`backend/apps/core/views/activation.py:52-84`).
- Одноразовые ссылки: 256 бит, SHA-256 и Fernet, срок и обмен телом POST
  (`backend/apps/core/services/links.py:19-53`); почта — `apps.integrations.mail`
  (`backend/apps/integrations/mail/services.py:27-37,82-96`).
- Вход и сессии: проверка пароля с блокировками (`backend/apps/core/services/login.py:102-126`),
  открытие сессии (`:153-175`), порог бездействия (`backend/apps/core/services/sessions.py:23-45`),
  ограниченная сессия и срок пароля (`backend/apps/core/middleware.py:152-181`).
- Права и меню: объединение ролей с кэшем
  (`backend/apps/core/services/permissions.py:62-83,135-165`); образец миграции
  прав и модуля — `backend/apps/core/migrations/0024_bots.py:11-19`.
- Группы: роли владельца, модератора и участника
  (`backend/apps/groups/models.py:55-77`); группового чата у группы нет.
- Мессенджер: `Chat` и `ChatMember` (`backend/apps/messenger/models.py:16-104`),
  `Message.author` (`:127-168`), создание группы
  (`backend/apps/messenger/services/chats.py:88-112`), удаление чата
  (`:229-264`), состав и видимость
  (`backend/apps/messenger/services/members.py:48-73,137-152`), отправка
  (`backend/apps/messenger/services/messages.py:55-73`), получатели уведомлений
  (`backend/apps/messenger/services/notify_rules.py:21-31,38-66`).
- Задачи: `Task.group` и модель (`backend/apps/tasks/models.py:18-76`),
  права (`backend/apps/tasks/services/access.py:34-38,84-97`), видимость
  списка (`backend/apps/tasks/services/list.py:20-34`), создание и назначение
  (`backend/apps/tasks/services/tasks.py:79-88,115-161`).
- Диск: вид хранилища (`backend/apps/disk/models.py:15-44`), доступ
  (`backend/apps/disk/services/storages.py:24-58,61-84`), загрузка и выдача
  (`backend/apps/disk/services/files.py:55-66,98-104`).
- Адреса и приложения: `backend/config/urls.py:46-50`,
  `backend/config/settings.py:43-71,83-98`; точки расширения —
  `backend/apps/core/extensions.py:18-26` (34 точки).
- Миграции до среза: `core 0024_bots`, `messenger 0006_chat_bots`,
  `tasks 0010_task_source`, `disk 0002_seed`. Новых cron нет: 46.

## Модель данных

### `core.User.kind` (`core 0025_collabs`)

| Поле | Тип | Правила |
|---|---|---|
| `kind` | `CharField(8)` | `employee` (по умолчанию), `guest`; индекс `core_user_kind_idx` |

Ограничение `core_user_kind_chk`: только `employee` и `guest`. Существующие
строки получают `employee`. Гость не получает ролей: `permissions.role_ids` и
`permissions.permissions_of` для `kind=guest` возвращают пусто,
`roles.set_user_roles` гостя отклоняет.

### `collabs 0001_initial`

#### `Collab`

| Поле | Тип | Правила |
|---|---|---|
| `title` | `CharField(200)` | 1–200 |
| `description` | `TextField(5000)` | необязательно |
| `owner` | FK `core.User` PROTECT | владелец, всегда участник |
| `chat` | OneToOne `messenger.Chat` PROTECT | `Chat(kind=group)`, название совпадает |
| `created_at`, `updated_at` | `DateTimeField` | — |
| `deleted_at` | `DateTimeField(null)` | мягкое удаление |

Частичная уникальность живого названия без учёта регистра
(`collabs_collab_title_uniq`); индексы `(deleted_at)`, `(owner)`.
`default_permissions = ()`.

#### `CollabMember`

| Поле | Тип | Правила |
|---|---|---|
| `collab` | FK `Collab` CASCADE | — |
| `user` | FK `core.User` PROTECT | сотрудник или гость |
| `role` | `CharField(9)` | `owner`, `moderator`, `member` |
| `created_at` | `DateTimeField` | — |

Уникальность `(collab, user)` — `collabs_member_uniq`; один владелец на
коллабу — `collabs_collab_owner_uniq`; проверка роли `collabs_member_role`;
индексы `(user)`, `(collab, role)`. Гость всегда `member`: проверка службы,
не БД (роль и вид лежат в разных таблицах).

#### `CollabInvite`

| Поле | Тип | Правила |
|---|---|---|
| `collab` | FK `Collab` CASCADE | — |
| `email` | `EmailField(254)` | почта гостя |
| `user` | FK `core.User` PROTECT | гость, созданный или найденный |
| `role` | `CharField(9)` | для гостя только `member` |
| `invited_by` | FK `core.User` PROTECT | автор приглашения |
| `token_hash` | `CharField(64, unique)` | SHA-256 кода |
| `code_encrypted` | `TextField` | Fernet-копия для письма |
| `expires_at` | `DateTimeField` | 7 дней |
| `used_at`, `revoked_at` | `DateTimeField(null)` | одноразовость и отзыв |
| `created_at` | `DateTimeField` | — |

Живое приглашение на пару «коллаба, почта» одно —
`collabs_invite_live_uniq`; индексы `(collab, -created_at)`, `(email)`.
Повторная отправка переиспользует `user(kind=guest)` и гасит прежний код.

### `tasks 0011_task_collab`

| Поле | Тип | Правила |
|---|---|---|
| `collab` | FK `collabs.Collab` SET_NULL, null | необязательная связь |

Индекс `(collab, status)` — `tasks_task_collab_status`; проверка
`tasks_task_scope_chk`: у задачи не может быть одновременно `group` и
`collab`. Задачи без коллабы не меняются.

### `disk 0003_collab`

| Поле | Тип | Правила |
|---|---|---|
| `kind` | `CharField(8)` | добавляется `collab` |
| `collab` | FK `collabs.Collab` CASCADE, null | только у диска коллабы |

Ограничение `disk_kind_owner` переписывается: `personal` — `owner` есть,
`group`/`collab` пусты; `common` — оба пусты; `group` — `group` есть,
`owner`/`collab` пусты; `collab` — `collab` есть, `owner`/`group` пусты.
Частичная уникальность `(collab)` при `kind=collab` — `disk_collab_uniq`.
Диск коллабы создаётся в транзакции создания коллабы и повторно
`get_or_create` при открытии. Схема `messenger` не меняется.

### Порядок миграций

| Миграция | Зависит от |
|---|---|
| `core 0025_collabs` | `core 0024_bots` |
| `collabs 0001_initial` | `core 0025_collabs`, `messenger 0006_chat_bots` |
| `tasks 0011_task_collab` | `tasks 0010_task_source`, `collabs 0001_initial` |
| `disk 0003_collab` | `disk 0002_seed`, `collabs 0001_initial` |

## Службы

### `apps.collabs`

- `services/access.py` — `role_of`, `is_member`, `member_ids`, `can_view`,
  `can_manage_members` (владелец и модератор), `can_edit` (владелец),
  `list_for(user)`, `can_use_list` (право `collabs.use` или членство),
  `require_member`, `require_manager`, `require_owner`.
  Не-член на странице коллабы — 404; гость вне своей коллабы — 404; действие
  без роли — 403.
- `services/collabs.py` — `create`, `rename`, `delete`, `disk_for`,
  `sync_chat_title`. Создание: коллаба, `Chat(kind=group)`, `ChatMember`
  владельца, `Disk(kind=collab)` в одной транзакции. Удаление мягкое:
  `deleted_at`, состав чата закрывается, приглашения гасятся, задачи и диск
  скрываются проверкой `collab.deleted_at`, гости без других коллаб
  обезличиваются.
- `services/members.py` — `add_employee`, `change_role`, `remove_member`,
  `leave`, `sync_chat`, `close_sessions`, `anonymize_guest`. Добавление,
  исключение и выход меняют `CollabMember` и `ChatMember` в одной
  транзакции; исключённому ставится `left_at`, история остаётся.
- `services/invites.py` — `invite_guest`, `reissue`, `revoke`, `exchange`,
  `accept`, `url_for`, `expire`. Новому гостю имя из формы пишется в
  `User.full_name`, существующему сохраняется прежнее; код 32 случайных байта,
  SHA-256 + Fernet, срок 7 дней, одноразовое использование; письмо —
  существующей почтовой службой через рендерер `collab.invitation`; код в
  письме, журнале и очереди не сохраняется.
- `services/guest_auth.py` — `login`, `logout`, `set_password`. Пароль — по
  политике портала, только после обмена ссылки; сессия 8 часов; TOTP не
  запрашивается; сотрудник на `/collab/login/` отклоняется общим отказом.
- `services/pages.py` — контекст списка и страницы коллабы: не более 10
  запросов к базе независимо от числа участников; чат — последние 50
  сообщений, задачи — до 100, файлы — корень диска.
- `audit_labels.py` — подписи событий `collab.*`; `mail_renderers.py` —
  рендерер приглашения; `extensions.py` — регистрация меню, подписей журнала
  и рендерера почты (существующие точки, новых нет).

### Изменения существующих служб

- `core.services.login` — `complete_guest` (запись `LoginAttempt`, журнал,
  `sessions.start`, без устройства и письма о новом устройстве); обычный
  `complete` не меняется.
- `core.services.permissions` — пустые права для `kind=guest`,
  `users_with` только сотрудники; `core.services.roles` — запрет ролей гостю;
  `core.services.links` — восстановление пароля только сотрудникам.
- `core.services.staff_search`, `org`, `groups`, `feed`, `search` — выборки
  сотрудников, оргструктуры, участников групп, ленты и поиска фильтруют
  `kind=employee`; гость не попадает в справочник, карточку сотрудника и
  подсказки.
- `messenger.services.members` — для гостя `visible_chats` пуст; «Общий чат»
  считает только сотрудников; `notify_rules` не адресует уведомления гостям и
  подписывает автора-гостя «Гость»; `chats.delete` не удаляет чат коллабы.
- `tasks.services.access`, `list`, `notify_rules`, `reminders` — видимость
  задачи по членству в коллабе, задача с удалённой коллабой не видна,
  назначение любому участнику коллабы (включая гостя), уведомления и
  напоминания только сотрудникам; для задач без коллабы назначение гостя
  запрещено.
- `disk.services.storages`, `files`, `links` — вид `collab`, доступ по
  членству, удалённая коллаба закрывает диск, `X-Accel-Redirect`, запрет
  публичных ссылок для диска коллабы; существующие лимиты, антивирус, версии
  и корзина переиспользуются.
- `notify` и почтовые каналы — получатели только `kind=employee`; письмо
  гостю одно — приглашение.

## Гость и изоляция

- **Учётная запись.** Гость — `core.User(kind=guest)` с состояниями
  `invited/active/blocked/dismissed`, без ролей и без TOTP. Создаётся при
  приглашении (`state=invited`, непригодный пароль), становится `active`
  после установки пароля по ссылке. Почта уникальна; если почта принадлежит
  сотруднику, а гость заблокирован или уволен, приглашение отклоняется.
- **Вход.** `/collab/login/`: почта и пароль, та же политика паролей,
  блокировка попыток и IP, журнал входов; сессия 8 часов; TOTP не
  запрашивается. Вход разрешён только `kind=guest` и `state=active`; сотрудник
  с этой формой не входит — после проверки пароля требуется гость, иначе
  общий отказ. Обычный `/login/` гостя также отклоняет, чтобы нельзя было
  получить ограниченную сессию в обход.
- **Компенсирующие меры NFR-859.** Ссылка 7 дней и одноразовая; пароль
  задаётся только по ссылке; блокировка попыток и IP; сессия 8 часов; доступ
  только к своим коллабам; журнал входов и действий.
- **Изоляция.** `GuestIsolationMiddleware` (ядро) при активной сессии гостя
  пропускает только `/collab`, `/collab/…`, `/static/`, `/media/`, `/health/`;
  остальное — 404, а не 403. `SessionGuardMiddleware` для гостя не применяет
  ограниченную сессию и срок пароля, но сохраняет бездействие и закрытие
  сессии извне. Чужая коллаба и несуществующая неотличимы.
- **Уведомления.** Каталог 66 не меняется. Уведомления мессенджера и задач
  создаются существующими видами для сотрудников; гостю они не адресуются,
  его непрочитанное и задачи видны на странице коллабы. Это следствие
  изоляции: страница `/notify/` вне разрешённой зоны.
- **ПДн.** Почта и имя — только для приглашения, входа и страницы участников
  коллабы; почта гостя на странице участников не выводится. В чате, задачах,
  диске, журнале и уведомлениях гость подписан «Гость». При
  исключении из последней коллабы или удалении коллабы приглашения и письма
  обезличиваются, запись гостя обезличивается (`email` — служебный адрес,
  `full_name` — «Гость», `state=dismissed`), строка остаётся ради PROTECT
  ссылок сообщений и задач. Физическое удаление строки невозможно без потери
  истории; это отличие от буквального «удалить запись» ADR-0033 п. 15
  зафиксировано в отчёте среза.

## Контракты

| Метод и путь | Доступ | Что делает | FR |
|---|---|---|---|
| `GET /collab/` | `collabs.use` или членство (сотрудник и гость); без права и членства — 403 | список своих коллаб | FR-1187, FR-1192 |
| `GET/POST /collab/new/` | `collabs.use`, сотрудник | создание: название, описание, чат, диск | FR-1187 |
| `GET /collab/<id>/` | членство | обзор: участники, чат, задачи, диск | FR-1187, FR-1193…1195 |
| `POST /collab/<id>/rename/` | владелец | название и название чата одной транзакцией | FR-1187, FR-1193 |
| `POST /collab/<id>/delete/` | владелец | мягкое удаление, доступ закрыт | FR-1197 |
| `GET /collab/<id>/members/` | членство | участники и роли | FR-1188 |
| `POST /collab/<id>/members/` | владелец, модератор | добавить сотрудника из справочника | FR-1188, FR-1196 |
| `POST /collab/<id>/members/<uid>/role/` | владелец | сменить роль; гость — только `member` | FR-1188, FR-1196 |
| `POST /collab/<id>/members/<uid>/remove/` | владелец, модератор | исключить; сессии гостя закрыть | FR-1196, FR-1197 |
| `POST /collab/<id>/leave/` | участник, кроме владельца | выход | FR-1197 |
| `GET/POST /collab/<id>/invites/` | владелец, модератор | приглашение гостя, список, отзыв | FR-1190, FR-1196 |
| `POST /collab/<id>/invites/<iid>/reissue/` | владелец, модератор | новый код, старый гаснет | FR-1190 |
| `POST /collab/<id>/invites/<iid>/revoke/` | владелец, модератор | отзыв | FR-1190 |
| `GET /collab/<id>/chat/` | членство | история чата | FR-1193 |
| `POST /collab/<id>/messages/` | членство | отправить сообщение | FR-1193 |
| `POST /collab/<id>/messages/<mid>/delete/` | автор | мягко удалить своё сообщение | FR-1193 |
| `GET /collab/<id>/tasks/<tid>/` | членство | карточка задачи коллабы | FR-1194 |
| `POST /collab/<id>/tasks/` | членство | создать задачу с `collab` | FR-1194 |
| `POST /collab/<id>/tasks/<tid>/status/` | права задачи | сменить статус | FR-1194 |
| `GET /collab/<id>/disk/` | членство | корень диска коллабы | FR-1195 |
| `POST /collab/<id>/disk/upload/` | членство, запись | загрузить файл до 100 МБ | FR-1195 |
| `GET /collab/<id>/disk/file/<fid>/download/` | членство, чтение | выдача через `X-Accel-Redirect` | FR-1195, NFR-861 |
| `GET /collab/join/` | без входа | страница ссылки; код читается из фрагмента | FR-1190 |
| `POST /collab/join/exchange/` | без входа | обмен кода телом POST | FR-1190, NFR-858 |
| `GET/POST /collab/join/password/` | сессия приглашения | пароль, активация и вход | FR-1189, FR-1190 |
| `GET/POST /collab/login/` | без входа | вход гостя без TOTP | FR-1191 |
| `POST /collab/logout/` | сессия гостя | выход | FR-1191, FR-1197 |

Код приглашения не ставится в путь: `/collab/join/` — страница, код лежит во
фрагменте и приходит на `/collab/join/exchange/` телом POST. Все POST — с
`{% csrf_token %}`; невидимый, чужой и удалённый объект — 404; действие без
роли — 403.

## Права, меню, модуль

- Миграция `core 0025_collabs`: право `collabs.use` («Создавать коллабы и
  приглашать гостей»), выдача встроенной роли «Администратор портала»;
  права **36 → 37**.
- Строка `PortalModule`: `collabs`, «Коллабы», порядок 5, не системный,
  префикс `/collab/`. Выключение модуля закрывает страницы и вход гостя, не
  удаляя строки.
- Пункт меню «Коллабы» (`collabs.use`, order 5, значок людей); меню
  администратора **35 → 36**. Отдельного админского пункта нет: управление
  внутри коллабы. У гостя своя оболочка коллабы без меню портала.
- Cron **46** без изменений; `POINTS` **34** без изменений; виды уведомлений
  **66** без изменений; назначения `StoredFile` **11** без изменений.
- `INSTALLED_APPS`: `apps.collabs` после `apps.documents`; маршруты
  подключаются в `backend/config/urls.py` под `apps.is_installed`.

## Этапы

### Этап 1. Модели, права, модуль, доступ

- T-33001: `collabs 0001_initial` — `Collab`, `CollabMember`,
  `CollabInvite`, ограничения, индексы и мягкое удаление.
- T-33002: `core 0025_collabs` — `User.kind`, право `collabs.use`, выдача
  администратору, строка `PortalModule`; тесты прав, реестра и гостя без ролей.
- T-33003: `tasks 0011_task_collab` и `disk 0003_collab` — поля, ограничения,
  индексы; тесты моделей и миграций.
- T-33004: `collabs/services/access.py` и `collabs/services/collabs.py` —
  роли, видимость, создание, переименование, мягкое удаление, обезличивание
  гостя.
- T-33005: сотруднические выборки `kind=employee` — справочник, оргструктура,
  роли, группы, лента, поиск, подсказки, уведомления.
- T-33006: независимое ревью этапа 1.

### Этап 2. Вход гостя и изоляция

- T-33007: `collabs/services/invites.py`, рендерер письма и шаблон —
  приглашение, срок, хэш и Fernet, повтор, отзыв, письмо.
- T-33008: `/collab/join/`, обмен кода, пароль, активация, членство и чат.
- T-33009: `/collab/login/`, `/collab/logout/`, `login.complete_guest`,
  сессия 8 часов, отказ сотруднику, блокировки.
- T-33010: `GuestIsolationMiddleware`, обход ограниченной сессии для гостя,
  порядок `MIDDLEWARE`, 404 вне `/collab/…`.
- T-33011: независимое ревью этапа 2.

### Этап 3. Чат, задачи, диск

- T-33012: жизненный цикл коллабы — чат `Chat(kind=group)`, диск, синхронное
  название, мягкое удаление, защита чата от удаления из мессенджера.
- T-33013: участники и роли — добавление сотрудника, смена роли, исключение,
  выход, синхронизация `ChatMember`, закрытие сессий гостя.
- T-33014: чат коллабы — история, отправка, удаление своего, подпись «Гость»,
  непрочитанное, бюджет запросов.
- T-33015: задачи — `Task.collab`, видимость, создание, статус, назначение
  участнику, включая гостя; уведомления и напоминания только сотрудникам.
- T-33016: диск — `Disk(kind=collab)`, доступ, загрузка, выдача
  `X-Accel-Redirect`, запрет публичных ссылок, nginx 105m для загрузки.
- T-33017: журнал `collab.*` — подписи, события без кода, пароля и текста.
- T-33018: независимое ревью этапа 3.

### Этап 4. Стенд, E2E, точные списки, приёмка

- T-33019: точные списки — права 37, меню 36, cron 46, `POINTS` 34,
  уведомления 66, `StoredFile` 11, `INSTALLED_APPS`, префикс модуля, nginx.
- T-33020: E2E — создание коллабы, приглашение гостя, вход без 2FA, изоляция,
  чат/задача/файл, исключение и удаление; 360 px.
- T-33021: отчёты, `specs/033-collabs/acceptance.md`, HANDOFF, полный прогон
  под замком, браузеры.
- T-33022: независимое ревью приёмки.

## Проверки и точные списки

- Полный прогон — под замком `crm-work/slice033/test.lock`, через
  `systemd-run --user` с `TimeoutStartSec=43200`, `systemd-inhibit`, файлами
  `full.status`, `full.log`, `full.exit`.
- E2E — `crm-work/slice033/browser/run-t33.sh <browser>`; браузеры
  chromium/firefox/edge/yandex.
- Права 36 → 37: `backend/tests/test_feed_seed.py:65,143,145`,
  `backend/tests/test_instructions_deploy.py:263`,
  `backend/tests/test_lists_seed.py:174,176`,
  `backend/tests/test_sd_sla_core_changes.py:35`,
  `backend/tests/test_sd_access.py:550`.
- Меню администратора 35 → 36: `backend/tests/test_tasks_deploy.py:297`,
  `backend/tests/test_instructions_deploy.py:214`,
  `backend/tests/test_messenger_deploy.py:508`,
  `backend/tests/test_lists_access.py:864`,
  `backend/tests/test_tasks_core_changes.py:301,310`.
- Cron 46, `POINTS` 34, уведомления 66, `StoredFile` 11 — без изменений, но
  сверить точными тестами: `test_lists_deploy.py:169`,
  `test_tasks_deploy.py:245`, `test_notify_deploy.py:321`,
  `test_kb_deploy.py:134`, `test_sd_deploy.py:424`,
  `test_instructions_deploy.py:188`, `test_feed_deploy.py:248`,
  `test_messenger_deploy.py:340`, `backend/tests/test_extensions.py:77`,
  `backend/tests/test_notify_catalog.py:205`,
  `backend/tests/test_messenger_deploy.py:484`.
- `INSTALLED_APPS`: `apps.collabs` после `apps.documents`
  (`backend/config/settings.py:43-71`); маршрут `/collab/…` в
  `backend/config/urls.py`; тесты хвоста приложений и реестра модулей.
- Nginx: `client_max_body_size 105m` в новом `location` для
  `^/collab/[0-9]+/disk/upload/$` в `deploy/nginx.conf` и
  `deploy/nginx.prod.conf`; `backend/tests/test_deploy_files.py:388-392`.
- Новые тесты: `test_collabs_models.py`, `test_collabs_core_changes.py`,
  `test_collabs_cross_apps.py`, `test_collabs_access.py`,
  `test_collabs_staff_filters.py`, `test_collabs_invites.py`,
  `test_collabs_join.py`, `test_collabs_guest_login.py`,
  `test_collabs_isolation.py`, `test_collabs_lifecycle.py`,
  `test_collabs_members.py`, `test_collabs_chat.py`,
  `test_collabs_tasks.py`, `test_collabs_disk.py`,
  `test_collabs_audit.py`, `test_collabs_deploy.py`; E2E —
  `backend/tests/e2e/test_t33_collabs.py`.
- Стенд: миграции `core 0025`, `collabs 0001`, `tasks 0011`, `disk 0003`;
  пересобрать `web`; worker `mail` перезапустить из-за нового рендерера;
  worker `notify` — из-за фильтра получателей; статика — после `build nginx`.

## Откат

- Обратимы `core 0025_collabs` (удаление `User.kind`, права, выдачи и строки
  `PortalModule`), `collabs 0001_initial` (удаление таблиц), `tasks 0011`
  (удаление `Task.collab`), `disk 0003` (удаление `Disk.collab` и вида
  `collab`).
- Перед откатом гости обезличиваются или удаляются: иначе `User.kind`
  теряется, и гости становятся сотрудниками без TOTP. Диски вида `collab`
  удаляются вместе с файлами; чаты коллаб удаляются до удаления таблиц, чтобы
  не остались осиротевшие групповые чаты.
- Сотрудники, рабочие группы, их задачи и диски, чаты и сообщения других
  видов, настройки прошлых срезов не переносятся и не теряются.
- Выключение модуля «Коллабы» закрывает `/collab/…` и вход гостя, не удаляя
  строки; сотрудники продолжают работать в портале, гости получают 404.
- Стенд не сбрасывается без решения владельца.