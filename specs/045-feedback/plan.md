---
id: PLAN-045
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-045, CONST, TGT-ARCH, TGT-NFR
основан_на: SPEC-045 sha256:293a545ea5d0f68cc7c33d532888d252bfe9f9ba5cb11d63a7d4233801fd1f5d
подпись: Максим | 2026-12-26T15:43+03:00 | sha256:1fcc21f602ccc1af9f734a6bc56242c06beb2604811637c46372b855cf3dc4b7
---

# План среза 045: обратная связь и развитие портала

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | Новое приложение `apps.feedback`; `polls` получает только необязательную связь `PollOption.feedback_item`; обратной зависимости ядра и `polls` от `feedback` нет | нет |
| настройка-без-кода | Статусы, релизы и очередь — данные; новый код не требует правки при смене очереди | нет |
| права и минимум доступа | Новое `feedback.manage` для очереди/модерации/создания опросов; обычные действия — всем активным; три встроенные роли не расширяются, кроме администратора | нет |
| аудит-изменений | Смена статуса/метки/порядка и создание/назначение роли — `audit.record` без текста обращения и ссылок | нет |
| пдн-152фз | Уведомления и журнал не содержат текст обращения, содержимое файлов, значения ссылок; вложения доступны только после проверки и видимым сотрудникам | нет |
| секреты-в-коде | Секретов нет; в отчётах `***` | нет |
| sql-только-параметры | ORM и параметризованные запросы; сырого SQL нет | нет |
| стек | Django 5.2, PostgreSQL 17, HTMX 2, существующие пакеты; новых нет | нет |
| тест-на-требование | Каждый FR-1301…1313 и NFR-907…910 закрыт тестом или артефактом | нет |
| один автор на файл | Общие файлы (`settings.py`, `polls/models.py`, `polls/services/create.py`) закреплены за этапами | нет |

## Технический контекст

- `backend/apps/polls`: модели `Poll`, `PollQuestion`, `PollOption`, `PollBallot`,
  `PollVote`; службы `services/create.py`, `listing.py`, `results.py`, `vote.py`;
  страницы `/polls/`, `/polls/new/`, `/polls/<id>/`; создание — `feed.moderate`.
- `backend/apps/feed/services/files.py` и `backend/apps/core/services/uploads.py`:
  загрузка `StoredFile`, проверка ClamAV через очередь `files` и точку
  `file_purposes`; `backend/apps/core/tasks.py` (`scan_file`).
- `backend/apps/core/models/files.py`: `StoredFile.Purpose` — добавить `feedback`.
- `backend/apps/core/services/{permissions,roles,audit}.py`; миграции ядра
  до `core 0027`; меню собирается точкой `menu_items`.
- Уведомления: каталог `notification_kinds` (`apps/core/extensions.py`),
  `apps/notify/services/kinds.py`, `dispatch.create`; виды ленты — образец.
- Визуальный слой: `backend/static/theme/portal.css` (срез 044), шаблоны
  `backend/templates/`; CSP: только внешние CSS/JS. Страница входа —
  `backend/templates/auth/login.html` (наследует `base_public.html` и
  `_assets.html`), внешние скрипты — `backend/static/js/*.js`.
- Стенд: `https://192.168.202.111:8031/`; пользователь стенда
  `vasilkov@gazpromvrn.ru` (pk 5, активен). Миграции применяются сервисом
  `migrate`; после обновления пересобираются `web`, `web-heavy`, `nginx`.

## Модель данных

### Новое приложение `feedback` (миграция `feedback 0001_initial`)

- **`FeedbackItem`**: `author` FK `core.User` PROTECT (`related_name="+"`),
  `kind` (`remark` / `idea`), `title` ≤200, `text` TextField, `status`
  (`new`/`review`/`accepted`/`in_progress`/`done`/`rejected`), `release_label`
  ≤100 (blank), `rank` PositiveInteger (по умолчанию 0), `created_at`,
  `updated_at`; `default_permissions=()`; check-ограничения на `kind`/`status`;
  индексы `(status, release_label, rank, pk)`, `(author, -created_at, -pk)`,
  `(-created_at, -pk)`.
- **`FeedbackLink`**: `item` FK CASCADE related `links`, `url` ≤500, `label`
  ≤200 blank, `order` PositiveInteger; до 10 ссылок проверяет служба.
- **`FeedbackAttachment`**: `item` FK CASCADE related `attachments`, `file`
  OneToOne `core.StoredFile` PROTECT (`related_name="+"`), `name` ≤255,
  `thumb` ≤255 blank, `uploaded_by` FK PROTECT, `uploaded_at`; до 5 файлов.
- **`FeedbackSupport`**: `item` FK CASCADE related `supports`, `user` FK
  `core.User` CASCADE, `created_at`; UniqueConstraint (`item`, `user`).
- **`StoredFile.Purpose.FEEDBACK`** — значение `feedback`; миграция ядра.

### Изменения ядра и опросов

- `core 0028_feedback_permission`: AlterField `StoredFile.purpose` с новым
  выбором и data-миграция права `feedback.manage` («Вести обратную связь,
  backlog и опросы»); выдача только встроенной роли «Администратор портала»;
  идемпотентно; обратная миграция удаляет право/значение.
- `polls 0003_polloption_feedback`: `PollOption.feedback_item` FK
  `feedback.FeedbackItem` SET_NULL null/blank related `poll_options`; индекс по
  `feedback_item`; данные старых опросов не меняются.
- Миграции только добавляющие; `feedback` не импортирует `polls` на уровне
  моделей (связь в `polls`), служба создания опроса из обращений вызывает
  `polls.services.create` из `apps.feedback`.

## Контракты

### Страницы и формы `feedback`

- `GET /feedback/` — активным сотрудникам: карточки обращений (20 на
  страницу), фильтры `status`, `mine=1`, `q`, сортировка `sort=rank|support|new`;
  пустое состояние; кнопка «Новое обращение». (FR-1301)
- `GET/POST /feedback/new/` — создание обращения; multipart-форма (файлы),
  `page`/`url` из GET или form; ошибки у полей; успех → `/feedback/<id>/`.
  (FR-1302, FR-1303, FR-1304)
- `GET/POST /feedback/<id>/edit/` — автор и только статус `new`; меняет
  заголовок/текст/ссылки/новые вложения; иначе 403/404. (FR-1302)
- `GET /feedback/<id>/` — карточка обращения: автор, тип, статус, ссылки,
  вложения, поддержка, список связанных опросов. (FR-1301, FR-1308)
- `POST /feedback/<id>/support/` — переключение поддержки; автору запрещено;
  ответ — redirect/HTMX-фрагмент карточки; счётчик и список. (FR-1305)
- `GET /feedback/<id>/files/<attachment_id>/` и `/thumb/` — только чистый
  файл; pending/quarantine не отдаются; проверка активного сотрудника.
  (FR-1304, NFR-908)
- `GET /login/` — поле пароля с внешней кнопкой-глазом `type="button"`,
  `aria-controls="id_password"`, `aria-pressed`; внешний скрипт переключает
  `type=password/text` и подпись, форму не отправляет и значение не сохраняет.
  (FR-1313)
- `GET /feedback/backlog/` — только `feedback.manage`: фильтры `status`,
  `release`, сортировка/очередь; форма смены статуса/метки и перемещения.
  (FR-1306, FR-1307)
- `POST /feedback/<id>/moderate/` — только `feedback.manage`: смена статуса и
  `release_label`; аудит; уведомление автору при смене статуса. (FR-1306,
  FR-1310, FR-1311)
- `POST /feedback/<id>/move/` — только `feedback.manage`, `direction=up|down`;
  меняет `rank` и сохраняет порядок; аудит. (FR-1307)
- `GET/POST /feedback/polls/new/` — только `feedback.manage`: принимает
  выбранные `ids` (2…10); GET показывает форму опроса с заполненными
  вариантами, POST создаёт `Poll` с одним вопросом и связанными вариантами;
  ошибки пределов — у формы. (FR-1308)

### Существующие маршруты

- `GET /polls/new/` — доступен при `feedback.manage` ИЛИ `feed.moderate`
  (`require_any_permission`), остальные проверки и форма прежние. (FR-1309)
- `GET /polls/<id>/` — в результатах/вопросе у варианта с обращением
  показывается ссылка на `/feedback/<id>/`; прежние опросы без ссылки не
  меняются. (FR-1308, FR-1312)

### Службы и файлы

- `services/links.py`: нормализация/проверка пути: только относительный путь
  `/...` или абсолютный URL того же хоста; запрет схем (`javascript:`,
  `data:`, `vbscript:`), `//`, backslash, управляющих символов; до 10;
  подстановка основного `page` только если он проходит проверку. (FR-1303)
- `services/files.py`: `MAX_FILES=5`, `MAX_FILE=20 МБ`, допустимые типы
  PNG/JPEG/WebP/PDF: изображения проверяются `uploads.reject_reason` и
  `detect_image`, PDF — по сигнатуре/расширению в службе `feedback` (GIF не
  принимается);
  `StoredFile` + `FeedbackAttachment`, постановка `scan_file`; точка
  `FilePurpose("feedback")` с `still_waiting`/`clean`/`found`; эскиз по
  образцу `feed.services.thumbs` (свой модуль, без импорта `feed`). (FR-1304)
- `services/support.py`: toggle поддержки в транзакции, запрет автора,
  уникальность. (FR-1305)
- `services/items.py`: создание/правка, статусы, метка релиза, rank
  (перемещение), аудит, уведомления, проверка прав. (FR-1302, FR-1306,
  FR-1307, FR-1310)
- `services/polls.py`: выбор `FeedbackItem` по ids, проверка 2…10, создание
  `Poll` через `polls.services.create` с расширением для связанных вариантов;
  обратная связь «опрос ↔ обращение». (FR-1308)

### Права, меню, уведомления, журнал

- Право `feedback.manage`; миграция `core 0028`; не встроенная роль «Развитие
  портала» создаётся на стенде через `core.services.roles.create_role` с этим
  правом и назначается Василькову М. В. через `roles.set_user_roles` с
  сохранением прежних ролей; миграции не создают эту роль, чтобы сохранить
  три встроенные роли. (FR-1309)
- Пункт меню `feedback`: `/feedback/`, «Обратная связь», порядок 9, иконка
  `icons/feedback.html`; виден всем активным; меню 37 → 38. (FR-1301)
- Уведомления `feedback.status` и `feedback.new`, модуль «Обратная связь»,
  каналы `portal`, `order` после `feed.*` (например 78, 79), без текста
  обращения/ссылок; каталог уведомлений обновляется (число видов +2).
  (FR-1310)
- Журнал: `feedback.item_status_changed`, `feedback.item_moderated`,
  `feedback.item_reordered`; русские подписи в `audit_labels`; before/after без
  `text`, `url`, `files`; поддержка не журналируется. (FR-1311)

## Изменения по файлам

### Backend

1. `backend/apps/feedback/{apps.py,models.py,urls.py,views.py,menu.py,notify_kinds.py,audit_labels.py,extensions.py}` — новое приложение; регистрация в `config/settings.py` (в конец `INSTALLED_APPS` после `apps.collabs`), `backend/config/urls.py`/подключение URL; `apps.feedback.apps.FeedbackConfig.ready()` регистрирует `menu_items`, `audit_labels`, `notification_kinds`, `file_purposes`.
2. `backend/apps/feedback/services/{items,links,files,support,polls}.py`, `forms.py`, шаблоны `backend/templates/feedback/{list,item,form,backlog,poll_form}.html`, статика `backend/static/feedback/feedback.css` (без литеральных цветов, только токены).
3. `backend/apps/core/models/files.py` — `Purpose.FEEDBACK`; `backend/apps/core/migrations/0028_feedback_permission.py` — AlterField + data-миграция `feedback.manage`; `backend/apps/polls/models.py`, `backend/apps/polls/migrations/0003_polloption_feedback.py` — FK; `backend/apps/polls/services/create.py` — поддержка связанных вариантов (обратно совместимо); `backend/apps/polls/views.py` — `require_any_permission` для `new`; шаблоны `polls/detail.html`, `polls/list.html`, `polls/new.html` — ссылки на обращения/выбор из обратной связи (минимально).
4. `backend/apps/feedback/management/commands/setup_feedback_role.py` (или служебный скрипт в `crm-work/slice045/`) — идемпотентно создаёт роль «Развитие портала» с `feedback.manage` и назначает её Василькову М. В.; запускается на стенде после миграций; логирует только имена/числа, без секретов.
5. `backend/templates/_assets.html` — при необходимости стиль `feedback/feedback.css` по namespace/view; без inline-стилей; `backend/templates/icons/feedback.html` — иконка пункта меню.
6. `backend/templates/auth/login.html`, `backend/templates/_assets.html`, `backend/static/js/password-toggle.js`, `backend/static/theme/portal.css` — кнопка-глаз у поля пароля и внешний обработчик; без inline `style`/скриптов (FR-1313).

### Тесты

6. `backend/tests/test_feedback_models.py` — модели, ограничения и миграции; `test_feedback_items.py` — создание/правка, пределы, ссылки, статусы, права, 403, совместимость; `test_feedback_support.py` — поддержка, уникальность, автор, сортировка; `test_feedback_files.py` — вложения, ClamAV, карантин, доступ, 360/тема; `test_feedback_backlog.py` — очередь, фильтры, порядок, аудит, уведомления; `test_feedback_polls.py` — выбор 2…10, создание опроса, связи, результаты, ручные опросы; `test_feedback_role.py` — право, роль, `/polls/new/`, меню; `test_feedback_deploy.py` — регистрация приложения/меню/статика/шаблоны; `test_login_password_toggle.py` — разметка и внешний скрипт показа пароля на `/login/`.
7. Регрессии: `test_permissions.py`, `test_org_permissions.py`, `test_polls_pages.py`, `test_polls_*`, `test_theme.py` (литеральные цвета/шкала/тени), `test_extensions.py`, тесты точных чисел меню/прав; браузерный проход (Playwright) для сценариев 1–6 на 360 px и роли Василькова.

## Интеграции

- Внешних систем нет. Файлы — существующий ClamAV через `StoredFile`/очередь
  `files`; почта/уведомления — существующий диспетчер (каналы `portal`;
  внешние каналы не обязательны в MVP). ПДн: в уведомления/журнал не попадают
  текст обращения, ссылки и вложения; имя автора — как в других модулях.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1301, FR-1302, FR-1303 | `test_feedback_items.py`, браузерный сценарий 1 |
| FR-1304, NFR-908 | `test_feedback_files.py`, проверка ClamAV и доступа |
| FR-1305 | `test_feedback_support.py`, браузерный сценарий 2 |
| FR-1306, FR-1307, FR-1311 | `test_feedback_backlog.py`, аудит |
| FR-1308 | `test_feedback_polls.py`, регрессия `polls` |
| FR-1309, FR-1310 | `test_feedback_role.py`, тесты уведомлений/меню |
| FR-1312, NFR-907, NFR-909, NFR-910 | регрессии, замер/тесты, `test_theme.py`, браузер 360 |
| FR-1313 | `test_login_password_toggle.py`, браузерный сценарий 6 |

## Порядок этапов

1. **Каркас, права, роль и модели.** `apps.feedback`, миграции `core 0028` и
   `feedback 0001`, `polls 0003`, меню/иконка, настройки; RED-тесты моделей и
   прав; создание роли/назначение на стенде — после миграций. Ревью, коммит.
2. **Обращения, ссылки, файлы, поддержка.** Службы, формы, страницы
   `/feedback/`, `/feedback/new/`, карточка, поддержка, вложения/ClamAV,
   шаблоны и стиль; RED → GREEN; браузер 360. Ревью, коммит.
3. **Модерация, backlog, уведомления, аудит.** Статусы, метка релиза, очередь
   и перемещение, уведомления `feedback.status`/`feedback.new`, журнал,
   подписи; RED → GREEN. Ревью, коммит.
4. **Опросы по предложениям.** Связь `PollOption`, создание из выбранных 2…10
   обращений, форма/шаблоны, ссылки в результатах и карточке, `polls.new`
   право; регрессия `polls`. Ревью, коммит.
5. **Показ пароля на входе.** Кнопка-глаз, внешний скрипт, стили в
   `portal.css`, RED → GREEN тестов разметки/поведения и браузерный сценарий
   входа; ревью, коммит; регрессия `test_login.py` и безопасности.
6. **Приёмка.** Полный серверный прогон, ворота, браузерные сценарии, отчёт
   `specs/045-feedback/acceptance.md`, независимое ревью приёмки; стенд и роль
   Василькова проверены.

Долгие прогоны — `systemd-run --user` со `*.status`/`*.log`/`*.exit`; тесты с
общей базой — под `crm-work/slice045/test.lock`; стенд не сбрасывать. Общий
файл — один автор за раз.

## Риски

- **Ломка точных чисел**: новое право, меню и виды уведомлений меняют точные
  списки тестов — обновляем ожидания в том же срезе, не ослабляя проверки.
- **Доступ к файлам**: ошибка в проверке статуса может отдать карантин или
  чужой файл — отдельные тесты на `pending`/`quarantine`/чужого.
- **Связь опросов**: изменение `polls.services.create` может задеть старые
  опросы — сохранить прежнюю сигнатуру и прогнать все тесты `polls`.
- **Права на стенде**: если `vasilkov@` имеет другие роли, назначение
  «Развитие портала» не должно их затирать — проверять набор ролей до/после.
- **Показ пароля**: обработчик должен работать без inline-скрипта под CSP и не
  отправлять форму; значение не попадает в DOM-атрибуты/логи/URL.
