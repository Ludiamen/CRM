---
id: PLAN-026
вид: план
статус: утверждён
версия: 3
зависит_от: SPEC-026, CONST, ADR-0025, REF-MOD-COMPANY, SPEC-002, SPEC-007, SPEC-008, SPEC-024, SPEC-025
основан_на: SPEC-026 sha256:296eb14fb040c34e7a0af264e2164668ac5579535c9e024fc82ea2eb82fde44f
подпись: Максим | 2026-12-04T20:09+03:00 | sha256:054553c32ffc143cf113cf5a203b0f5588d8501439d1cb7b0d122c24264b8044
---

# План среза 026: схема структуры, рабочие отчёты и автосообщения

**Цель:** реализовать CAP-07, CAP-81 и CAP-76 по SPEC-026: схему структуры
только для чтения, недельный рабочий отчёт с подтверждением и оценкой,
автоматические сообщения о приёме и увольнении.

**Архитектура:** новые модели и службы живут в `apps.org` рядом со
структурой и отсутствиями. Публичные контракты — `org.services.reports`
(отчёты, получатели, видимость, хранение), `org.services.schema`
(раскладка схемы), `org.services.announcements` (сообщения о переходах).
Ядро публикует `core.user_activated` и добавляет `transition_id` к
`core.user_dismissed`. Лента получает поле `feed.Post.service` и службу
публикации служебной записи. Мессенджер переиспользует
`messages.send_system`. Новых приложений и зависимостей нет.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Alpine.js, обычный
JS и SVG для холста, Playwright, RQ cron. Внешних библиотек не добавляем.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| модуль-приложение | `org` вызывает ленту и мессенджер только через публичные службы под `apps.is_installed`, без импорта чужих моделей на уровне модуля | нет |
| настройка-без-кода | сроки отчётов и переключатели автосообщений — строки настроек и экраны `org.manage` | нет |
| аудит-изменений | журнал пишет действия отчётов, настройки и очистку без текста | нет |
| пдн-152фз | текст, планы и комментарий не попадают в журнал, события, уведомления и внешние каналы; сроки очистки — настройки | нет |
| эталон-не-копия | раскладка, карточки и стили свои; тексты свои; чужие файлы не копируются | нет |
| тест-на-требование | матрица P1…P33 → этап → тест в разделе «Проверка» | нет |
| спека-прежде-кода | план опирается на утверждённую SPEC-026 | нет |
| стек-интерфейс | шаблоны Django + HTMX, Alpine.js для состояния холста; SPA нет | нет |

## Технический контекст

- `backend/apps/org/` — модели структуры и отсутствий, миграции `0001`–`0003`;
  службы `structure`, `approvers`, `absences`, `availability`;
  представления структуры, отсутствий, календаря; `stand.py`, `extensions.py`,
  `notify_kinds.py`, `audit_labels.py`, `tasks.py`.
- `backend/apps/core/` — `User.state`, `accounts.complete_activation`,
  `accounts.dismiss`, шина `core.events`; последняя миграция `0021`.
- Существующие подписчики `core.user_dismissed`: `notify.services.cleanup.
  on_dismissed` и `knowledge.services.subscriptions.on_user_dismissed`
  принимают только `user_id, actor_id`; при добавлении `transition_id` их
  сигнатуры расширяются совместимо (`transition_id=None, **_`) в этапе 6,
  иначе шина проглотит `TypeError` и штатная очистка не выполнится.
- `backend/apps/feed/` — `Post`, `FeedComment.service`, `visibility`,
  `posts.publish`, `task_source`, `notify_rules`, `likes`; миграции до `0003`.
- `backend/apps/messenger/` — `chats.general`, `messages.send_system`,
  `MessengerSettings.general_chat_enabled`.
- `backend/apps/notify/` — каталог видов, `dispatch.create_once`.
- `backend/config/cron.py` — регистрация задач; текущие числа: каталог 62,
  пунктов меню 26, cron-задач 38, `POINTS` 31.
- Шаблоны — `backend/templates/org/`; стили и скрипты — `backend/static/org/`;
  CSP запрещает встроенный `<style>`.
- Тесты — `backend/tests/`; E2E — `backend/tests/e2e/`; общий замок БД —
  `crm-work/slice026/test.lock`; длинные прогоны — `systemd-run --user`.

## Модель данных

### `org.WorkReport` (миграция `org 0004_reports_announcements`)

- `author` — FK `core.User`, PROTECT, `related_name="work_reports"`;
- `week_start` — `DateField`, понедельник 00:00 по Москве;
- `week_end_exclusive` — `DateField`, следующий понедельник 00:00;
  `week_end_exclusive = week_start + 7` дней проверяется службой и
  ограничением `week_end_exclusive > week_start`; последний день недели —
  `week_end_exclusive - 1 день` (воскресенье). Все расчёты хранения,
  членства и активации используют исключительную границу;
- `text` — `TextField`; `plans` — `TextField(blank=True, default="")`;
- `state` — `submitted|confirmed`, по умолчанию `submitted`;
- `submitted_at` — `DateTimeField`; `is_late` — bool;
- `confirmer` — FK `core.User`, SET_NULL, null; `confirmed_at` — null;
- `rating` — `positive|negative|none`, по умолчанию `none`;
- `comment` — `CharField(500, blank=True, default="")`;
- `version` — `PositiveIntegerField(default=1)`;
- `text_cleared_at` — `DateTimeField(null=True, blank=True)`;
- `created_at`, `updated_at`.
- Ограничения: уникальность `(author, week_start)`; допустимые состояния и
  оценки; `week_end_exclusive > week_start`. Индексы:
  `(author, -week_start)`, `(state, week_end_exclusive)`,
  `(week_end_exclusive, text_cleared_at)`.

### `org.WorkReportRecipient`

- `report` — FK `WorkReport`, CASCADE, `related_name="recipients"`;
- `user` — FK `core.User`, PROTECT;
- `basis` — `head|deputy|manage`;
- `unit` — FK `org.Unit`, SET_NULL, null (для `manage` — null);
- уникальность `(report, user)`; индекс `(user, report)`.
- Снимок создаётся только при первой сдаче и не пересобирается.

### `org.WorkReportSettings` (одна строка, pk=1)

- `text_retention_months` — 1–120, default 12;
- `history_retention_months` — 12–120, default 36;
- `updated_at`, `updated_by` SET_NULL.
- Ограничения диапазонов; строка создаётся миграцией данных.

### `org.AnnouncementSettings` (одна строка, pk=1)

- `chat_on_hire`, `feed_on_hire`, `chat_on_dismiss` — bool, default True;
- `updated_at`, `updated_by` SET_NULL; ограничение одной строки.

### `org.AnnouncementLog`

- `transition_id` — `UUIDField`;
- `event` — `hire|dismiss`; `channel` — `chat|feed`;
- `status` — `pending|posted|skipped|failed`; начальная запись — `pending`;
- `user` — FK `core.User`, PROTECT;
- `created_at`; уникальность `(transition_id, channel)`;
  индекс `(transition_id)`, `(created_at)`.
- Журнал — постоянный технический ключ защиты от повторного старого
  перехода; задачей хранения отчётов не удаляется. Удаление сообщения в
  чате/ленте по сроку не снимает защиту. Политика хранения самого журнала
  в срез не входит.

### `feed.Post.service` (миграция `feed 0004_post_service`)

- `service` — bool, default False; прежние записи получают False.
- Публичная служба `feed.services.posts.publish_service(author, text)`:
  создаёт `Post(kind=post, author=author, to_all=True, service=True)`,
  вектор поиска и живое обновление; без упоминаний, вложений, ПДн-проверки
  и уведомлений.
- `visibility` продолжает показывать запись всем; «Мои», фильтр автора,
  строка автора, поиск, уведомления комментариев и лайков учитывают
  `service` и показывают «Служебная запись».

### События ядра

- `core.user_activated` — новое событие `user_id`, `actor_id`,
  `transition_id` (UUID), публикуется только при переходе `invited → active`.
- `core.user_dismissed` — к прежним полям добавляется `transition_id`.
- `complete_activation` и `dismiss` создают UUID один раз на переход;
  существующие подписчики игнорируют лишнее поле.

## Контракты

| Маршрут | Метод | Право | Что делает | FR |
|---|---|---|---|---|
| `/structure/schema/` | GET | `staff.view` | холст схемы, карточки, линии и данные для локального поиска | FR-1054…1058 |
| `/reports/` | GET | `staff.view` | список отчётов и «не сдан» | FR-1065, FR-1066, FR-1071 |
| `/reports/new/` | GET/POST | `staff.view` | форма за выбранную неделю | FR-1059, FR-1060, FR-1062 |
| `/reports/<int:pk>/` | GET | видимость отчёта | карточка и действия | FR-1063…FR-1065 |
| `/reports/<int:pk>/edit/` | GET/POST | автор | правка с версией | FR-1062 |
| `/reports/<int:pk>/confirm/` | POST | получатель | подтверждение с оценкой | FR-1063 |
| `/reports/<int:pk>/reopen/` | POST | подтвердивший, `org.manage` | отмена подтверждения | FR-1064 |
| `/reports/settings/` | GET/POST | `org.manage` | сроки хранения | FR-1070 |
| `/settings/announcements/` | GET/POST | `org.manage` | переключатели каналов | FR-1073 |

- Команды отчёта несут ожидаемую `version`: создание — `version=0`
  (записи ещё нет), сохранённая запись начинается с `version=1`; правка,
  подтверждение, отмена и очистка — текущая версия отчёта. Несовпадение —
  отказ «состояние изменилось» без побочных действий. Уникальность
  `(author, week_start)` остаётся защитой гонки двух созданий. Настройки
  отчётов и автосообщений версии не несут; их конкурентная правка
  разрешается последней записью с аудитом «было/стало».
- Фрагменты HTMX: карточка отчёта и строки списка; полная страница — по
  прямому адресу. Права проверяются на представлении, а не в шаблоне.
- JSON-поиска нет: данные узлов, руководителей и участников входят в
  начальный ответ страницы; поиск и «Найти меня» работают локально. Бюджет
  1,5 МБ NFR-801 считается вместе с этими данными.

## Права и видимость

- `org.services.reports.can_view(actor, report)`: автор; получатель из
  снимка; текущий допустимый получатель автора; держатель `org.manage`.
  Уволенный и приглашённый не входят; заблокированный не проходит вход.
- `can_confirm(actor, report)`: только получатель из снимка или текущий
  допустимый получатель автора; автор не подтверждает. Административное
  право `org.manage` само по себе решения не даёт, но не снимает обычное
  основание: администратор, который является руководителем, заместителем
  или вошёл в fallback-набор, подтверждает на общих основаниях. Посторонний
  администратор вне набора не подтверждает. Дополнительно — состояние
  `submitted`, текст не очищен.
- `visible_reports(actor)`: пакетный QuerySet без запроса на строку.
- «Не сдан» — только последняя завершённая неделя, текущая структура:
  `active`, членство создано раньше `week_end_exclusive` по Москве, есть
  допустимый получатель, нет отчёта. Бюджет — не больше 6 запросов на
  список; расчёт идёт одним индексом на всех сотрудников, без вызова
  получателей на строку.
- Схема — `staff.view`; изменения только через существующие формы
  `/structure/…` и `org.manage`.

## Получатели отчёта

- В `org.services.approvers` добавляется `eligible_with_basis(employee,
  author=None, allowed_states=None)`: общий обход уровней с основанием
  `head|deputy|manage` и номером узла.
- `allowed_states` — политика допустимости, применяемая **внутри каждого
  уровня до проверки пустоты**. Для отчётов передаётся `("active",
  "blocked")`; приглашённый руководитель не останавливает обход, и
  получателем становится активный руководитель вышестоящего уровня.
- `eligible_approvers` вызывает тот же движок с `allowed_states=None` и
  сохраняет наблюдаемое поведение 025 без изменений; режим 025 покрыт
  прежними тестами.
- `org.services.reports.recipients_for(employee)`:
  - исключает самого сотрудника;
  - передаёт политику `active|blocked`; `invited` и `dismissed` исключаются
    на каждом уровне;
  - дедуплицирует по человеку, выбирая `head`, затем `deputy`, затем
    `manage`, при равенстве — меньший `path`;
  - возвращает список `(user, basis, unit)`.
- Для списка «не сдан» и напоминаний — `recipients_for_many(user_ids)`:
  один индекс (членства, руководители, администраторы) на всю порцию и
  расчёт в памяти; повторного чтения на каждого сотрудника нет.
- Снимок пишется в `WorkReportRecipient` в транзакции первой сдачи.

## Блокировки, версии и гонки

1. Создание отчёта: `unique(author, week_start)` — второй параллельный
   запрос получает `IntegrityError` и понятный отказ.
2. Правка, подтверждение, отмена, очистка: `select_for_update` строки
   отчёта, затем проверка `version` и состояния; успех увеличивает версию.
3. Очистка берёт те же строки под `select_for_update`, проверяет
   `text_cleared_at` и `due`; пользовательская команда, пришедшая после
   очистки, получает отказ по версии или по флагу очистки.
4. Ошибка или устаревшая версия не пишут решение, событие и уведомление.
5. Уведомления и события — после фиксации, вне блокировок.
6. Расчёт получателей и «не сдан» — пакетный, без блокировок структуры.

### Переходы пользователя и автосообщения

- `complete_activation`: в транзакции `select_for_update` строки `core.User`,
  проверка `state == invited`, запись `state=active, activated_at`, генерация
  `transition_id`, событие после фиксации. Конкурирующий вызов со старым
  объектом видит `active` и события не даёт.
- `dismiss`: порядок блокировок прежний — корень структуры
  (`org.services.people.dismiss`) → строка `core.User`; проверка состояния
  и запись `dismissed_at` идут под блокировкой, затем событие с
  `transition_id`.
- Обработчик `org.services.announcements` для каждого канала отдельно:
  1) **до** отправки создаёт или находит `AnnouncementLog` по
     `(transition_id, channel)` в отдельной вложенной транзакции
     (savepoint) и фиксирует начальный статус `pending`; конфликт INSERT
     (`IntegrityError`) откатывает только этот savepoint, после чего строка
     перечитывается;
  2) затем берёт найденную строку под `select_for_update` **вне** savepoint
     отправки — замок держится до конца обработчика и переживает откат
     отправки; конкурирующий обработчик ждёт на этой строке;
  3) `posted`/`skipped` — канал окончательно пропускается; `failed` или
     `pending` — попытка; терминальные статусы не понижаются;
  4) проверяет настройку, наличие приложения и общий чат; при пропуске
     пишет `skipped` под тем же замком;
  5) во внутреннем savepoint создаёт сообщение или служебную запись и
     ставит `posted`; сообщение и отметка фиксируются вместе. Ошибка
     откатывает только этот savepoint — сообщение не остаётся;
  6) после отката, удерживая строку под замком, пишет `failed`; конкурент
     не мог зафиксировать `posted`, пока замок удерживался. Исключение
     наружу не выходит.
- Каналы независимы: успех чата не откатывается ошибкой ленты, и наоборот.
  Повтор `failed` возможен только при повторной доставке того же события.
- Конкурирующие доставки одного `(transition_id, channel)` сериализуются
  уникальностью и замком строки; второе сообщение не создаётся, поздний
  `failed` не перезаписывает `posted`/`skipped`.

## Уведомления

- `org.report_submitted` — `order 285`, модуль «Рабочие отчёты», каналы
  портал и почта, `once=True`; адресаты — снимок; `object_ref =
  org.report:<pk>:submitted:<version>`.
- `org.report_confirmed` — `order 286`, портал и почта, `once=True`;
  адресат — автор; `object_ref = org.report:<pk>:confirmed:<version>`.
- `org.report_due` — `order 287`, портал, `once=True`; адресат — автор;
  `object_ref = org.report_due:<user_id>:<week_start>`.
- Единственный путь создания — `dispatch.create_once` из службы после
  фиксации; автоподписка видов на шину не используется.
- `still_relevant` различается по виду:
  - `submitted`/`confirmed` разбирают
    `org.report:<pk>:<suffix>:<version>`: отчёт существует, версия
    совпадает, текст не очищен, получатель (для `submitted`) или автор
    (для `confirmed`) вправе видеть отчёт; ссылка ведёт на карточку;
  - `due` разбирает `org.report_due:<user_id>:<week_start>`: отчёта за
    неделю ещё нет, неделя — последняя завершённая, окно напоминания
    открыто, автор проходит критерии FR-1066; ссылка ведёт на
    `/reports/new/?week=<week_start>`.
- Внешний текст — «Рабочий отчёт», «Рабочий отчёт подтверждён», «Нужно
  сдать рабочий отчёт», без содержимого.
- Правка и отмена подтверждения уведомлений не создают.

## Фоновые задачи

- `org.tasks.report_reminders` — очередь `maintenance`, cron UTC `0 6 * * *`
  (09:00 MSK), `job_timeout=300`. Берёт последнюю завершённую неделю,
  проверяет критерии FR-1066, создаёт `org.report_due` через `create_once`.
  Окно — до следующего понедельника 00:00; повторный запуск дубля не даёт.
- `org.tasks.purge_reports` — очередь `maintenance`, cron UTC `40 21 * * *`
  (00:40 MSK), `job_timeout=600`. Одна задача выполняет:
  1) очистку текста, планов и комментария при
     `add_months(week_end_exclusive, text_retention_months) <= today`;
  2) удаление отчёта и снимка при
     `add_months(week_end_exclusive, history_retention_months) <= today`.
  Срок отсчитывается от исключительной границы `week_end_exclusive`;
  последний день недели используется только в подписи периода.
  Порции по 500, журнал — только количество; повтор идемпотентен.
  `AnnouncementLog` задачей не удаляется: это постоянный технический ключ
  FR-1077.
- Календарные месяцы считает `org.services.dates.add_months` (выделяется
  из `org.tasks._add_months`; день прижимается к концу месяца, поведение
  025 сохраняется тестами). Сегодняшняя дата — московская, не UTC.

## Точки расширения `org`

- `menu_items` — «Рабочие отчёты», `order 26`, право `staff.view`.
- `notification_kinds` — три вида, `order 285–287`.
- `audit_labels` — `report.submitted`, `report.updated`,
  `report.confirmed`, `report.reopened`, `report.text_cleared`,
  `report.purged`, `report.settings_changed`,
  `announcements.settings_changed`; поля `week_start`,
  `week_end_exclusive`, `rating`, `basis`, `count`,
  `text_retention_months`, `history_retention_months`, `chat_on_hire`,
  `feed_on_hire`, `chat_on_dismiss`; объекты `work_report`,
  `report_settings`, `announcement_settings`.
- `stand_reset` — удалить `AnnouncementLog`, `AnnouncementSettings`,
  `WorkReportRecipient`, `WorkReport`, `WorkReportSettings`; создать
  строки настроек; служебные записи ленты стирает сброс ленты.
- `OrgConfig.ready()` — подписки `core.user_activated` и
  `core.user_dismissed` на `announcements`; импорт ленты и мессенджера —
  только внутри обработчиков.

## Этапы

### Этап 1 — модели, миграции, настройки, сброс

- RED: `tests/test_report_models.py`, `tests/test_report_migration.py`.
- `org.WorkReport`, `WorkReportRecipient`, `WorkReportSettings`,
  `AnnouncementSettings`, `AnnouncementLog`; миграция
  `org 0004_reports_announcements` с данными настроек.
- `feed.Post.service`; миграция `feed 0004_post_service`.
- `stand_reset`, `audit_labels`, `extensions.py` (без готовых видов и меню).
- Тесты: ограничения, уникальность, значения по умолчанию, миграции на
  чистой базе, сброс стенда, `service=False` у старых записей.
- Ревью этапа: `docs/reviews/CODE-026-stage1.md`.

### Этап 2 — получатели, служба отчётов, версии

- RED: `tests/test_report_recipients.py`, `tests/test_report_service.py`,
  `tests/test_report_races.py`.
- `approvers.eligible_with_basis`; `reports.recipients_for`; создание,
  правка, подтверждение, отмена, версия, снимок, журнал и события.
- Тесты: прямые руководители, заместители, вышестоящий, `org.manage`,
  приглашённый руководитель не останавливает обход, состояния записей,
  дедупликация и основание, пустой набор, пакетный расчёт, неизменный
  снимок, устаревшая версия, создание с `version=0`, администратор-руководитель
  подтверждает, посторонний администратор нет, гонки
  создания/правки/подтверждения/отмены.
- Ревью этапа: `docs/reviews/CODE-026-stage2.md`.

### Этап 3 — хранение, уведомления, cron

- RED: `tests/test_report_retention.py`, `tests/test_report_notify.py`.
- Три вида уведомлений, `create_once`, `still_relevant`, внешние тексты;
  `report_reminders`, `purge_reports`; `config.cron.py`; настройки сроков
  (служба) и аудит.
- Тесты: адресаты, правка без повторного уведомления, повторное
  подтверждение после отмены, напоминание в окне и после смены недели,
  очистка текста/планов/комментария, запрет старой недели, удаление,
  идемпотентность, границы месяцев (дата до срока, ровно на сроке,
  короткий месяц), уменьшение срока.
- Обновить точные списки каталога (62 → 65): `test_notify_catalog.py`,
  `test_notify_catalog_2.py`, `test_notify_prefs.py`,
  `test_messenger_notify_2.py`, `test_org_permissions.py`,
  `test_notify_admin.py`; cron (38 → 40): `test_deploy_files.py`,
  `test_messenger_deploy.py`, `test_tasks_deploy.py`,
  `test_lists_deploy.py`, `test_tasks_core_changes.py`,
  `test_instructions_core_changes.py`.
- Ревью этапа: `docs/reviews/CODE-026-stage3.md`.

### Этап 4 — интерфейс отчётов и настроек

- RED: `tests/test_report_views.py`.
- `/reports/`, форма, карточка, подтверждение, отмена, `/reports/settings/`;
  меню; внешний CSS; 360 px; портальный виджет недели.
- Тесты: матрица прав, фильтры, «не сдан» только последняя неделя, 404,
  настройки и аудит, 360 px, меню; посторонний администратор читает, но
  не подтверждает отчёт с активным руководителем.
- Обновить меню (26 → 27): `test_permissions.py`,
  `test_org_permissions.py`, `test_lists_access.py`,
  `test_messenger_deploy.py`, `test_tasks_deploy.py`,
  `test_tasks_core_changes.py`.
- Ревью этапа: `docs/reviews/CODE-026-stage4.md`.

### Этап 5 — схема структуры

- RED: `tests/test_schema_views.py`.
- `org.services.schema` (раскладка, счётчики и данные для локального
  поиска одним-двумя запросами); `/structure/schema/`, `schema.js`,
  `schema.css`; ссылка со страницы структуры.
- Тесты: карточки и линии, прямые счётчики, локальный поиск «е/ё» без
  сетевых запросов, обычный участник, несколько совпадений и членств,
  «Найти меня», без JS, 360 px, бюджет запросов и размер ответа.
- Ревью этапа: `docs/reviews/CODE-026-stage5.md`.

### Этап 6 — автосообщения

- RED: `tests/test_announcements.py`, `tests/test_feed_service_post.py`.
- `core.user_activated` и `transition_id` у увольнения; повторное чтение
  пользователя под блокировкой и проверка реального перехода; подписчики
  `org`; совместимое расширение сигнатур
  `notify.services.cleanup.on_dismissed` и
  `knowledge.services.subscriptions.on_user_dismissed`; `AnnouncementLog`;
  транзакционный алгоритм каналов; `feed.Post.service` и
  `publish_service`.
- Скрытие технического автора в «Мои», фильтре, поиске и уведомлениях;
  серверные запреты `visibility.can_edit/can_delete`, `posts.edit/delete`
  и меню для служебной записи; запрет задачи из неё; настройки
  `/settings/announcements/`.
- Тесты: активация и увольнение через настоящую шину, очистка уведомлений
  и подписок после увольнения, каналы, выключенный чат, отсутствие
  приложений, повтор события, конкурентная активация со старых объектов,
  управляемое чередование «ошибка A → ожидание B → откат A → B видит
  `failed` и отправляет», поздний `failed` не понижает `posted`,
  параллельная доставка одного перехода, частичный сбой, сохранённый
  `failed`, повтор `failed`, новый переход после возврата, статусы
  `posted/skipped/failed`, отсутствие объявлений задним числом,
  комментарии и лайки, прямые GET/POST правки и удаления служебной записи
  автором и модератором, обычные записи без регрессии, удаление служебной
  записи по общему сроку ленты, повтор того же `transition_id` после
  удаления сообщения не создаёт нового, права и тексты.
- Ревью этапа: `docs/reviews/CODE-026-stage6.md`.

### Этап 7 — браузеры, полный прогон, приёмка

- E2E `backend/tests/e2e/test_t26_reports_schema.py` и
  `test_t26_announcements.py` в Chromium, Firefox, Edge и Яндекс Браузере:
  схема с поиском и «Найти меня»; сдача/подтверждение/отмена отчёта;
  сообщение о приёме в чате и ленте; увольнение в чате; 360 px.
- Полный серверный прогон через `systemd-run --user` с файлами
  `crm-work/slice026/full.status`, `full.log`, `full.exit`; общий замок
  `crm-work/slice026/test.lock`.
- `specs/026-structure-reports-announcements/acceptance.md` с таблицей
  FR → T → тест → пункт приёмки; отчёт `docs/reviews/ACCEPT-026.md`
  независимым ревьюером.
- Стенд: миграции `org 0004`, `feed 0004`; `build web`/`nginx`;
  `up -d --force-recreate`; сброс — только по решению владельца.

## Проверка

| Пункт SPEC | Этап | Вид проверки | Тест |
|---|---|---|---|
| P1 схема | 5 | серверный | `test_schema_views.py` |
| P2 карточки/счётчики | 5 | серверный | `test_schema_views.py` |
| P3 масштаб/прокрутка | 5 | E2E | `test_t26_reports_schema.py` |
| P4 поиск | 5 | серверный + E2E | `test_schema_views.py`, `test_t26_reports_schema.py` |
| P5 без JS/360 | 5 | серверный + E2E | `test_schema_views.py`, `test_t26_reports_schema.py` |
| P6 поля/лимиты | 1–2 | серверный | `test_report_models.py`, `test_report_service.py` |
| P7 неделя/срок | 2 | серверный | `test_report_service.py` (воскресенье, следующий понедельник, ровно 12:00) |
| P8 получатели | 2 | серверный | `test_report_recipients.py` |
| P9 создание/правка | 2 | серверный | `test_report_service.py` |
| P10 подтверждение | 2 | серверный | `test_report_service.py` (включая администратора вне набора) |
| P11 отмена | 2 | серверный | `test_report_service.py` |
| P12 видимость | 4 | серверный | `test_report_views.py` |
| P13 «не сдан» | 3–4 | серверный | `test_report_service.py`, `test_report_views.py` |
| P14 напоминание | 3 | серверный | `test_report_notify.py` |
| P15 уведомления | 3 | серверный | `test_report_notify.py` |
| P16 журнал/события | 2–3 | серверный | `test_report_service.py`, `test_report_notify.py` |
| P17 хранение/настройки | 3 | серверный | `test_report_retention.py` |
| P18 меню/форма | 4 | серверный + E2E | `test_report_views.py`, `test_t26_reports_schema.py` |
| P19 событие активации | 6 | серверный | `test_announcements.py` |
| P20 настройки | 6 | серверный | `test_announcements.py` |
| P21 приём | 6 | серверный + E2E | `test_announcements.py`, `test_t26_announcements.py` |
| P22 увольнение | 6 | серверный + E2E | `test_announcements.py`, `test_t26_announcements.py` |
| P23 служебная запись | 6 | серверный | `test_feed_service_post.py`, `test_announcements.py` |
| P24 идемпотентность | 6 | серверный | `test_announcements.py` |
| P25 схема 500/2 000 | 5 | нагрузочный | `test_report_queries.py` |
| P26 схема без запросов | 5 | E2E | `test_t26_reports_schema.py` (перехват сети, поиск и «Найти меня») |
| P27 1 000 отчётов | 4 | нагрузочный | `test_report_queries.py` |
| P28 ПДн | 3–4 | серверный | `test_report_notify.py`, `test_report_views.py` |
| P29 гонки | 2–3, 6 | конкурентный | `test_report_races.py`, `test_announcements.py` |
| P30 очистка | 3 | серверный | `test_report_retention.py` |
| P31 автосообщения | 6 | серверный | `test_announcements.py` |
| P32 точные списки | 3–6 | серверный | `test_extensions.py`, `test_notify_catalog.py`, `test_notify_prefs.py`, `test_messenger_notify_2.py`, `test_lists_access.py`, `test_tasks_core_changes.py`, `test_instructions_core_changes.py`, `test_*_deploy.py` |
| P33 360/внешние файлы | 4–5 | E2E | `test_t26_reports_schema.py` |

Браузерные проекты: Chromium, Firefox, Edge, Яндекс Браузер. Полный прогон —
на общем замке БД, с `systemd-run` и сохраняемыми `status/log/exit`.

## Точные списки, которые меняются осознанно

- Каталог уведомлений: 62 → 65 (три вида 285–287). Обновить
  `tests/test_notify_catalog.py`, `test_notify_catalog_2.py`,
  `test_notify_prefs.py`, `test_messenger_notify_2.py`,
  `test_org_permissions.py`, `test_notify_admin.py`; проверить точные
  наборы кодов и порядок, а не только число.
- Меню: 26 → 27 (пункт «Рабочие отчёты», order 26). Обновить
  `test_permissions.py`, `test_org_permissions.py`,
  `test_lists_access.py`, `test_messenger_deploy.py`,
  `test_tasks_deploy.py`, `test_tasks_core_changes.py`.
- Cron: 38 → 40 (`report_reminders`, `purge_reports`). Обновить
  `test_deploy_files.py`, `test_messenger_deploy.py`,
  `test_tasks_deploy.py`, `test_lists_deploy.py`,
  `test_tasks_core_changes.py`, `test_instructions_core_changes.py`.
- `POINTS` остаётся 31; новые точки расширения не добавляются.
- `stand_reset` получает новые таблицы и строки настроек; тест порядка
  сброса обновляется.
- Служебные интеграции (этап 6) обновляют тесты увольнения уведомлений и
  базы знаний, чтобы новые поля события не ломали прежние подписчики.

## Риски и как их снимаем

- **ПДн в отчётах.** Тексты не попадают в журнал, события и уведомления;
  очистка общая, очищенный отчёт только для чтения; тесты на внешний текст
  и журнал.
- **Историческая обязанность.** «Не сдан» считается только для последней
  недели по текущей структуре; ограничение записано в SPEC, а не выдаётся
  за историю.
- **Снимок получателей.** Создаётся один раз, основание и узел хранятся;
  текущие получатели дают доступ, но не меняют снимок.
- **Гонки.** Версия и `select_for_update` на каждой изменяющей команде;
  отдельные тесты на двух соединениях.
- **Очистка против правки.** Обе команды сериализуются по строке и версии;
  после очистки правка и повторная сдача запрещены.
- **Автосообщения.** `transition_id`, повторное чтение пользователя под
  блокировкой, журнал каналов и транзакционная отправка; прежние подписчики
  увольнения расширяются совместимо; отсутствие приложений и частичный
  сбой проверяются отдельными тестами.
- **Служебная запись.** Скрытие технического автора во всех путях,
  серверные запреты правки/удаления и задачи, а не только кнопки; тесты
  «Мои», поиска, лайков, уведомлений и прямых POST автора и модератора.
- **Схема.** Раскладка и данные поиска на сервере, поиск локальный,
  один-два запроса, без библиотек; нагрузочный тест 500 узлов и перехват
  сети в E2E.
- **Точные списки.** Обновляются в одном этапе с кодом; расхождение ловят
  тесты каталога, меню, cron и развёртывания.
- **Стенд.** Миграции без сброса; служебные записи и отчёты появляются
  только после действий; сброс — по решению владельца.

## Вне плана

- Редактирование схемы, перетаскивание узлов, копирование интерфейса.
- Дневной и месячный отчёт, настраиваемая частота, шаблоны, учёт времени.
- Файлы, задачи и события как хранимые части отчёта.
- Смена администратора, внешние каналы автосообщений.
- Массовая сдача, импорт и CSV отчётов.
- Историческая реконструкция пропусков за прошлые недели.
