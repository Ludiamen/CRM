---
id: PLAN-025
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-025, CONST, REF-MOD-COMPANY, SPEC-002, SPEC-012, SPEC-016
основан_на: SPEC-025 sha256:07911698b70e880ff88055590895a1693400dab21a2b6ff90f807930c8eb6c00
подпись: Максим | 2026-12-03T19:17+03:00 | sha256:6acc91ae5c30a771fb631975a063f93cbc4f77abc9390bf46396c8d2e8339c01
---

# План среза 025: отсутствия и согласование отпусков

**Цель:** реализовать CAP-09 и CAP-80 по SPEC-025: справочник типов,
график отсутствий, создание и правка, согласование отпусков и командировок,
занятость и возврат открытых заявок, перенос `unavailable_until`, экспорт,
уведомления и настраиваемые сроки хранения.

**Архитектура:** всё живёт в `apps.org` рядом со структурой. Публичные
контракты — `org.services.absences` (запись, переходы, активация, очистка),
`org.services.approvers` (допустимые согласующие), `org.services.availability`
(занятость для заявок и календаря). Отдельного приложения нет. Согласования
среза 014 не расширяются. Фоновые задачи идут в очередь `maintenance` через
`config.cron`; событий шины и уведомления — существующие механизмы.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright, RQ cron.
Новых внешних зависимостей нет.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| модуль-приложение | отсутствия и согласующие — публичные сервисы `org`; заявки и календарь вызывают их, а не модели | нет |
| структура не переопределяется | членство, руководители, заместители и `org.manage` остаются SPEC-002 | нет |
| недоступность не дублируется | после миграции единственный источник — `org.Absence`; `unavailable_until` удаляется | нет |
| согласования не переписываются | отпуск идёт встроенным маршрутом, шаблоны `approvals` не меняются | нет |
| тест-на-требование | матрица P1…P25 → этап → тест в разделе «Проверка» | нет |
| пдн-152фз | тип/причина/комментарий не в журнале, событиях и внешних каналах; сроки хранения — настройки | нет |
| настройка-без-кода | типы отсутствий — данные; сроки хранения — настройки `org.manage` | нет |

## Технический контекст

- `backend/apps/org/` — модели `Unit`, `Membership`, `UnitRole`,
  `WorkCalendar`; сервисы `structure`, `availability`, `calendar`;
  страницы `/structure/`; миграции `0001`, `0002`.
- `backend/apps/core/models/accounts.py:48-53` — старые поля
  `unavailable_until`, `unavailable_note`, `unavailable_by`, `unavailable_at`;
  последняя миграция ядра — `0020_groups_permissions`.
- `backend/apps/servicedesk/services/distribution.py:85-142` — `return_ticket`
  и подписчик `availability.changed`; правила очередей SPEC-012.
- `backend/apps/calendar/services/availability.py:32-80` — занятость
  планировщика; сейчас читает `unavailable_until`.
- `backend/apps/notify/` — каталог видов, `dispatch.create` и
  `dispatch.create_once` (однократное уведомление на получателя, вид и объект).
- `backend/config/cron.py` — регистрация ночных задач `rq cron`; очередь
  `maintenance`.
- `backend/templates/org/` — шаблоны структуры; стили — внешним файлом,
  встроенный `<style>` запрещён CSP.
- `backend/apps/org/stand.py` — сброс стенда; новые модели добавляются явно.
- Все записи — в транзакции действия; тесты с общей БД — под
  `crm-work/slice025/test.lock`; длинные прогоны — `systemd-run`.

## Модель данных

### `org.AbsenceType` (миграция `org 0003_absences`)

- `code` — `SlugField(max_length=32, unique=True)`;
- `title` — `CharField(64)`;
- `order` — `PositiveSmallIntegerField`;
- `active` — bool, по умолчанию True;
- `requires_approval` — bool;
- `system` — bool, по умолчанию False; системный тип нельзя удалить,
  переименовать, выключить и показать в форме создания;
- `created_at`, `updated_at`.

Данные: `vacation` (ежегодный отпуск, требует согласования),
`business_trip` (командировка, требует), `sick_leave` (больничный, не требует),
`unpaid_leave` (отгул за свой счёт, не требует), `unavailable`
(недоступность, системный, не требует, скрыт).

### `org.AbsenceSettings` (там же)

Одна строка `pk=1`: `reason_retention_months` (1–120, по умолчанию 12),
`history_retention_months` (12–120, по умолчанию 36), `legacy_migrated_at`
(null — маркер переноса), `updated_at`, `updated_by` (SET_NULL).
Создаётся миграцией данных.

### `org.Absence` (там же)

- `user` — FK `core.User` PROTECT, related_name `absences`;
- `type` — FK `AbsenceType` PROTECT;
- `start_date`, `end_date` — DateField;
- `state` — `pending|approved|rejected|cancelled`;
- `author` — FK `core.User` PROTECT `null=True, blank=True`, related_name `+`;
  пусто только у перенесённых записей, где старый `unavailable_by` был NULL;
  обычное создание и правка требуют автора в службе (FR-1040);
- `reason` — `CharField(500, blank=True)`;
- `approver` — FK `core.User` SET_NULL null, related_name `+`;
- `decided_at` — DateTimeField null;
- `decision_comment` — `CharField(500, blank=True)`;
- `version` — PositiveIntegerField, по умолчанию 1;
- `migrated` — bool; `migrated_from_at` — DateTimeField null (метаданные
  старой отметки);
- `release_applied_at` — DateTimeField null;
- `release_epoch` — PositiveIntegerField, по умолчанию 1; увеличивается при
  смене состояния/типа/дат, но не при правке причины/комментария;
- `release_applied_epoch` — PositiveIntegerField null;
- `legacy_stage` — `preliminary|final` null; `preliminary` — копия этапа 1,
  которую заменит сверка перед `core 0021`;
- `created_at`, `updated_at`.

### `org.AbsenceReleaseTicket` (там же)

Прогресс активации без содержимого заявки: `absence` FK CASCADE, `epoch`,
`ticket_id`, `outcome` (`returned|skipped`), `processed_at`; уникальность
`(absence, epoch, ticket_id)`. Строка создаётся в одной транзакции с
возвратом заявки, поэтому повтор эпохи не трогает уже обработанную T1,
даже если её вручную снова назначили отсутствующему.

Ограничения и индексы:

- `CheckConstraint(end_date >= start_date)` — `org_absence_dates_order`;
- `CheckConstraint(state in …)` — `org_absence_state`;
- индекс `(user, start_date, end_date)` — `org_absence_user_dates`;
- индекс `(state, end_date)` — `org_absence_state_end`;
- предел 366 дней проверяется службой (разница дат включительно), а не
  выражением БД: сообщение об ошибке должно быть понятным.
- Пересечения — служба под advisory-замком пользователя; отдельного
  exclusion-ограничения нет, `btree_gist` в проекте не установлен.

### Миграции и перенос

1. `org 0003_absences` — модели, индексы, данные типов и настроек.
2. В той же миграции (RunPython, батчами по 500) перенос
   `core.User.unavailable_*` в `org.Absence` по FR-1049:
   - конец — `unavailable_until`;
   - если конец раньше даты миграции — архивная запись `start=end`;
   - иначе `start=дата миграции`, без зависимости от `unavailable_at`;
   - разбиение на куски ≤366 дней без зазоров;
   - причина — `unavailable_note` (до 500), автор — `unavailable_by` (может
     быть NULL), `migrated_from_at` — `unavailable_at`, `created_at` —
     `unavailable_at` или момент миграции, `migrated=True`,
     `legacy_stage="preliminary"`, `state=approved`, `type=unavailable`;
   - куски, покрывающие сегодня, получают `release_applied_at=NULL`;
   - маркер `AbsenceSettings.legacy_migrated_at`; повторный запуск ничего
     не делает.
3. `core 0021_remove_unavailability` — удаление четырёх полей; точные
   зависимости: `org 0003_absences → {org 0002, core 0020}` и
   `core 0021 → {core 0020, org 0003}`. Перед `RemoveField` выполняется
   **сверка legacy**, а не догон по концу:
   - старые HTTP-пути уже удалены, новых записей `unavailable_*` нет;
   - для каждого пользователя удаляются все его записи
     `legacy_stage="preliminary"` (только они; обычные новые отсутствия
     не трогаются);
   - по текущему `User` создаются финальные записи по правилу FR-1049
     (или ни одной, если отметку сняли), с `legacy_stage="final"`;
   - это корректно покрывает продление, снятие, изменение примечания,
     автора или timestamp при том же конце — старые куски заменяются,
     а не дополняются;
   - удаление полей идёт в той же транзакции после сверки.
   Исторические модели берутся через `apps.get_model`, alias —
   `schema_editor.connection.alias`, дата миграции — одна московская дата.
   Проверка графа: чистая база и обновление с состояния `core 0020`.
4. `org 0004_absence_permissions` не нужен: новых прав нет.

До `core 0021` предварительные записи `legacy_stage="preliminary"` не
участвуют в занятости, видимости и согласовании: в переходный период
источник — старые поля, которые ещё работают. После сверки записи получают
`legacy_stage="final"` и становятся обычными согласованными отсутствиями.

## Контракты

### `org.services.approvers`

- `eligible_approvers(employee, *, author, on_date=None) -> list[User]` —
  алгоритм FR-1042; исключения на каждом уровне; массовые запросы, без N+1.
- `can_decide(actor, absence) -> bool` — actor в текущем наборе.
- Вспомогательная `_unit_heads(unit_ids, exclude_ids)` — один запрос
  членств с пометками head/deputy и `select_related("user")`.

### `org.services.absences`

- `create(actor, *, user, type_code, start_date, end_date, reason="")` —
  проверка прав FR-1040, пересечений FR-1039, согласующих FR-1041/1042,
  запись, аудит, событие, уведомления, активация FR-1048.
- `update(actor, absence, *, version, type_code, start_date, end_date, reason)` —
  переходы FR-1046, проверка версии, пересечения, повторная активация.
- `cancel(actor, absence, *, version)` — отмена по FR-1046/1047.
- `decide(actor, absence, *, version, approve, comment="")` — решение
  FR-1043; отказ без комментария; повторное решение — ошибка `already_decided`.
- `settings()/save_settings(actor, reason_months, history_months)` —
  настройки хранения.
- `apply_activation(absence, *, today=None)` — фиксирует эпоху
  `absence.release_epoch` и версию на входе, затем вызывает
  `release_for_user(user_id, until, epoch=..., absence_id=...)`. Если запись
  согласована и покрывает сегодня, после успешного прохода **условно**
  ставит `release_applied_at` и `release_applied_epoch` только при
  неизменных версии, эпохе, состоянии и датах; иначе маркер не ставится.
  Строка прогресса `AbsenceReleaseTicket` создаётся вместе с возвратом
  каждой заявки.
- `reset_activation(absence, *, today=None)` — при потере покрытия сегодня
  ставит `release_applied_at=NULL`, `release_applied_epoch=NULL` и
  увеличивает `release_epoch`, чтобы новый проход начал новую эпоху.
- `purge_reasons(now=None)`, `purge_history(now=None)` — задачи хранения.
- `resync_pending(user_ids=None)` — пересчёт согласующих; при `None` или
  событии `access.changed` безопасно пересчитывает **все** незавершённые
  заявки порциями (не только переданных пользователей), потому что событие
  несёт старых/новых руководителей, а не подчинённых.

### `servicedesk.services.distribution` (минимальное расширение)

- `return_ticket_from(ticket_id, *, expected_assignee_id, actor=None,
  reason="unavailable", ip=None)` — в собственной транзакции блокирует
  `Ticket`, проверяет, что он не закрыт и ответственный всё ещё
  `expected_assignee_id`; иначе возвращает `False`. Затем вызывает
  существующий `return_ticket` (снятие и распределение по режиму).
  Вызывается только из `release_for_user`; прямых правок `Ticket` из
  `org` нет.
- `release_for_user(user_id, until, *, epoch, absence_id, progress,
  reason="unavailable")` — `progress` — публичный протокол с
  `is_done(ticket_id)` и `mark_done(ticket_id)`; его реализует `org`, чтобы
  `servicedesk` не импортировал чужую модель `AbsenceReleaseTicket`.
  Выбирает открытые заявки, назначенные сотруднику, и для каждой, которой
  ещё нет в прогрессе, выполняет `return_ticket_from` и `progress.mark_done`
  в **той же транзакции**. Возвращает число обработанных. Повтор эпохи
  пропускает уже обработанные заявки, даже если их вручную назначили
  обратно.
- `on_availability_changed(*, user_id, until=None, actor_id=None,
  source="manual", **_)` — для `source="absence"` только информационное
  событие, возврат не запускает (его владелец — `org.absences`); для
  ручных источников переходного периода работает как раньше.
- `org` **публикует** `availability.changed` после фиксации с полным
  payload: `user_id=absence.user_id`, `until` (необязательный), `actor_id`
  (необязательный), `source="absence"`, `absence_id`, `epoch`. Шина
  вызывает `handler(**data)`, поэтому `user_id` обязателен и совместим со
  старым подписчиком; тот пропускает `source="absence"`, поэтому двойного
  возврата нет и SPEC FR-1051 соблюдается.

### `org.services.availability`

- `is_unavailable(user, on_date=None) -> bool` — согласованное отсутствие
  покрывает дату.
- `unavailable_ids(ids, on_date=None) -> set[int]` — один запрос.
- `busy_ranges(user_ids, start, end) -> dict[int, list[tuple[date, date]]]` —
  для календаря; согласованные записи, пересекающиеся с окном.
- `is_unavailable`/`unavailable_ids` сохраняют сигнатуры SPEC-012, поэтому
  `servicedesk.services.distribution` и `access` не меняются.

### `org.services.absence_views` (или `views/absences.py`)

- `GET /absences/` — день/неделя/месяц, фильтры тип/подразделение/состояние,
  «Только отсутствующие»; видимость FR-1044.
- `GET/POST /absences/new/` — форма; выбор сотрудника для руководителя
  и администратора.
- `GET /absences/<id>/` — карточка; действия по состоянию и роли.
- `GET/POST /absences/<id>/edit/` — правка с версией.
- `POST /absences/<id>/cancel/`, `POST /absences/<id>/decide/`.
- `GET /absences/export.csv` — CSV по FR-1045.
- `GET/POST /settings/absences/` — типы и сроки хранения (`org.manage`).

### Уведомления и `object_ref`

- Ключ однократности — `object_ref = f"org.absence:{pk}:{version}:{kind_suffix}"`,
  где `kind_suffix` — `requested|created|decided|changed|cancelled`.
  Длина ≤64; версия в ключе различает повторную подачу и повторное решение.
- Единственный путь создания — прямой `notify.services.dispatch.create_once`
  из сервиса отсутствий после фиксации; автоподписка вида на событие **не**
  используется (иначе `dispatch.create` создаст дубль).
- `NotificationKind`:
  - `still_relevant(user_id, object_ref)` разбирает `object_ref`, загружает
    отсутствие и возвращает False, если записи нет, версия не совпала или
    пользователь больше не входит в допустимый набор/не вправе видеть
    запись; это отменяет отложенную доставку потерявшему право;
  - `external_text_of(object_ref)` возвращает безопасный текст «Заявка на
    отсутствие» или «Решение по заявке» без типа, дат и причины;
  - `available` — тот же расчёт, что видимость FR-1044;
  - `channels` — портал по умолчанию, внешние каналы только по настройкам;
  - `events=()` — вид не подписывается на шину автоматически.
- Для отмены фактический согласующий получает уведомление с `object_ref`
  своей версии; проверка `still_relevant` не отзывает его только потому,
  что он больше не входит в текущий набор — в ключе есть отдельный суффикс
  `cancelled` и адресат фиксируется при создании уведомления.

### Фоновые задачи

- `org.tasks.sync_absences` — очередь `maintenance`, cron UTC `5 21 * * *`
  (00:05 MSK), `job_timeout=600`. Выбирает `state=approved`,
  `start_date<=today<=end_date`, `release_applied_at is null`, сортировка
  `start_date,user_id,pk`, порция 100. Для каждой записи —
  `release_for_user` и затем отдельной транзакцией `release_applied_at`.
  Ошибка одной записи логируется, маркер остаётся пустым, следующая
  запись продолжается; следующий запуск догоняет. Конкуренция с
  правкой/отменой: запись перечитывается под блокировкой, при смене
  состояния/дат пропускается.
- `org.tasks.purge_reasons` — cron UTC `20 0 * * *` (03:20 MSK),
  `job_timeout=600`, порции 500. Отсечка для каждой записи:
  `due = add_calendar_months(end_date, reason_retention_months)`, где день
  прижимается к последнему дню целевого месяца только если такого дня нет
  (31 января + 1 месяц = 28/29 февраля). Очистка разрешена при
  `due <= moscow_today()`; сравнивается именно `due`, а не `end_date`.
- `org.tasks.purge_history` — тот же запуск после причин, порции 500.
  `due = add_calendar_months(end_date, history_retention_months)`; запись
  удаляется при `due <= moscow_today()`. Если срок истории меньше срока
  причины, запись удаляется раньше очистки текстов — это допустимо;
  порядок фиксируется тестом.
- Граничные тесты: 31 января + 1 месяц, 29 февраля високосного года + 12,
  обычный день внутри месяца, ровно день наступления срока, оба срока
  для причины и для всей записи.
- Обе задачи идемпотентны, не трогают `end_date >= today`, пишут в журнал
  только количество; cron зарегистрирован в `config/cron.py`.

### Точки расширения `org`

- `menu_items` — пункт «Отсутствия», `order 25` (между «Структурой» 20
  и «Календарём» 30), право `staff.view`.
- `notification_kinds` — пять видов (`org.absence_requested`,
  `org.absence_created`, `org.absence_decided`, `org.absence_changed`,
  `org.absence_cancelled`), `order 280–284`, модуль «Отсутствия».
- `audit_labels` — действия `absence.created/updated/cancelled/approved/
  rejected/migrated/purged`, поля и значения.
- `stand_reset` — удаление `AbsenceReleaseTicket`, `Absence`, `AbsenceType`,
  `AbsenceSettings` и повторное создание типов/настроек.
- `access.changed` — подписчик `resync_pending`.

## Порядок блокировок

1. Advisory-ключ `org:absence:user:<user_id>` — **исключительный** для
   создания, правки, отмены и решения; для чтения не берётся.
2. Строка `Absence` — `select_for_update` после advisory-ключа.
3. Возврат заявок: **одна заявка — одна транзакция**. Внутри неё
   `Ticket` (`select_for_update`) → `QueueRule` (`select_for_update`) —
   ровно как в существующем `assign_or_notify`. Между заявками блокировки
   `QueueRule` не удерживаются, поэтому цикл «активация держит Q и ждёт T2,
   ручное снятие держит T2 и ждёт Q» не возникает.
4. Уведомления и события — после фиксации, вне блокировок.

`release_for_user` не оборачивает весь цикл возврата в одну транзакцию:
он выбирает список номеров заявок, затем для каждой вызывает
`return_ticket_from` и в той же транзакции `progress.mark_done(ticket)`.
После успешного прохода отдельной транзакцией условно ставит
`release_applied_at/epoch`, только если версия, эпоха, состояние и даты не
изменились. Падение в середине оставляет маркер пустым; повтор пропускает
уже записанные заявки, даже если их вручную назначили обратно, и
обрабатывает остаток.

Для решения и отмены: прочитать `pk`/`user_id` без блокировки, взять
advisory-ключ пользователя, затем `select_for_update` записи и проверить
`version`; несовпадение — `stale_version` без изменений. Один порядок
«пользователь → запись» исключает цикл с распределением заявок, которое
берёт заявку раньше; возврат заявок идёт после отпускания строки отсутствия
и не смешивает блокировки двух заявок.

Во время прохода каждая итерация перечитывает состояние/эпоху отсутствия:
отмена или смена дат увеличивает `release_epoch`, старая эпоха прекращает
обработку на следующей заявке, а финальный маркер старой эпохи не ставится.
Новая эпоха начинает свой список прогресса; уже снятые заявки без
назначения повторно не двигаются.

## Протокол подсчёта запросов

### Область видимости пакетно

До фильтров и выгрузки строится общий набор номеров записей, а не
`can_decide` на строку:

- `org.services.absence_visibility.scope_ids(viewer)`:
  - `org.manage` — все;
  - согласованные — свои записи (`user_id=viewer`) плюс записи сотрудников
    поддеревьев `managed_units(viewer)` — два подзапроса;
  - «на согласовании» — `user_id=viewer OR author_id=viewer` плюс все
    pending, где viewer входит в допустимый набор (пакетно). Сотрудник,
    для которого руководитель создал заявку, видит её, даже если не автор
    и не согласующий;
  - отклонённые/отменённые — `user_id=viewer OR author_id=viewer`, плюс
    администратор. Автор чужой записи сохраняет чтение и после потери
    руководящей роли.
- Шаблон получает готовый `QuerySet`/список номеров и подписи людей,
  предзагруженные одним запросом; `can_decide` в шаблоне не вызывается.
- Тот же `scope_ids` используется карточкой, CSV и проверкой
  `still_relevant` уведомлений; отдельного «своего» правила в шаблонах нет.
- Бюджет: не больше 6 запросов на график/карточку/CSV независимо от числа
  записей и членств; отдельно считаются запросы меню/прав, которые делает
  общая оболочка.

### Точечные контракты

- `unavailable_ids`: 1 запрос на набор сотрудников и дату.
- `busy_ranges`: 1 запрос отсутствий на окно; включительные даты
  преобразуются в московский полуоткрытый интервал
  `[start 00:00, end+1 00:00)`, окно обрезается; запроса на день нет.
- `eligible_approvers` одного сотрудника: не больше 3 запросов; для
  графика вместо него используется пакетный набор видимости.
- Экспорт CSV: те же запросы, что график, без N+1.

### Замер NFR-792

- Набор: 1 000 отсутствий, 200 сотрудников, 20 pending, несколько членств
  и поддеревьев; отдельно набор с 500 pending.
- Метод: холодный и 5 тёплых прогонов, p50/p95, `CaptureQueriesContext`;
  предел 1 с на стенде разработки; числа и число запросов —
  `crm-work/slice025/load/measure025.log`.
- Сравнение малого и большого наполнения: число запросов одинаковое;
  время растёт не быстрее линейного.

## Старые пути недоступности и их судьба

| Путь | Что делает | Действие среза |
|---|---|---|
| `core/views/me.py:145` | личная форма «недоступен до» | убрать форму; ссылка на «Отсутствия» |
| `core/views/staff_actions.py:185` | карточка сотрудника, отметка недоступности | убрать действие; карточка показывает отсутствия |
| `org/views/members.py:161-190` | отметка в карточке узла | убрать обработчик; ссылка на форму отсутствия |
| `core/services/accounts.set_availability` | запись старых полей | удалить вместе с полями; вызовы перевести на `absences.create` |
| `org/services/availability.set_for_head` | проверка руководителя для старой отметки | удалить; права проверяет `absences.create` |
| `calendar/services/availability.py:70-79` | чтение `unavailable_until` | перевести на `org.services.availability.busy_ranges` (этап 3) |
| `tests/test_sd_012_*`, `tests/test_calendar_planner.py`, `tests/test_notify_admin.py`, `tests/support_servicedesk.py`, `tests/load/fill_tickets.py`, `tests/e2e/test_t12_03.py` | старые сценарии | переписать на отсутствия, сохранив проверки SPEC-012 |
| `servicedesk/management/commands/e2e_queue_links_seed.py` | заполняет `unavailable_until` | создавать согласованное отсутствие |
| `core 0021` | удаление полей | только после перевода всех строк выше (этап 3) |

Старый POST после среза не должен оставлять второй механизм отметки: форма
удаляется, прямой POST получает 404/410, новых записей `unavailable_*` нет.
`unavailable_until` не удаляется на этапе 1: данные копируются как
`legacy_stage="preliminary"`, но старые пути ещё работают до этапа 3, иначе
промежуточный этап был бы заведомо сломан. Перед `RemoveField` в `core 0021`
выполняется сверка: предварительные записи заменяются по актуальному
состоянию `User`, обычные новые отсутствия не трогаются.

## Этапы

### Этап 1 — модели, миграции, перенос, сброс стенда

- RED: тесты моделей и миграции `tests/test_absence_models.py`,
  `tests/test_absence_migration.py`.
- Модели `AbsenceType`, `Absence`, `AbsenceSettings`; миграция
  `org 0003_absences`; перенос по FR-1049; данные типов. Поля
  `unavailable_*` пока остаются: их удаление — этап 3.
- `stand_reset` чистит новые таблицы и создаёт типы/настройки.
- Тесты: типы, системный тип, ограничения дат, версия, настройки,
  перенос NULL/будущей/просроченной отметки, пустой автор, `created_at`,
  разбиение 366, маркер повтора, граф миграций на чистой базе; изменения
  между `org 0003` и `core 0021` — продление, снятие отметки, правка
  примечания/автора при том же конце; сверка заменяет preliminary-записи
  и не трогает обычные.
- Ревью этапа: `docs/reviews/CODE-025-stage1.md`.

### Этап 2 — согласующие и переходы состояний

- RED: `tests/test_absence_approvers.py`, `tests/test_absence_service.py`.
- `approvers.eligible_approvers` по FR-1042; создание, правка, отмена,
  решение по FR-1040…1047; пересечения под advisory-замком; версия.
- Аудит и события `org.absence_*`; уведомления — заготовки видов.
- Тесты: дерево и несколько членств, исключение автора/сотрудника,
  вышестоящий, администратор, пустой набор, смена типа, возврат на
  согласование, отклонение без комментария, гонки создания/решения.
- Ревью этапа: `docs/reviews/CODE-025-stage2.md`.

### Этап 3 — занятость, возврат заявок, календарь

- RED: `tests/test_absence_availability.py`, дополнения
  `tests/test_sd_012_*.py`, `tests/test_calendar_planner.py`.
- `availability.is_unavailable/unavailable_ids/busy_ranges`; правка
  `calendar.services.availability.busy`; `apply_activation`/`reset_activation`
  на всех переходах; `distribution.release_for_user` и
  `return_ticket_from`; `on_availability_changed` больше не удерживает
  `QueueRule` между заявками.
- Перевод старых путей из таблицы выше: формы и POST убираются, тесты
  SPEC-012 переписываются на отсутствия; затем `core 0021` со сверкой
  legacy и `RemoveField`. Этап 3 не передаётся дальше, пока все старые
  тесты и новые тесты не зелёные.
- Задачи `org.tasks.sync_absences` (активация и догон) в `config.cron`.
- Тесты: pending не занят, approved занят, возврат при создании/подтверждении/
  правке/смене типа/переносе, будущее начало, догон, идемпотентность,
  сброс отметки, приватность планировщика; частичный сбой с ручным
  возвратом T1 отсутствующему не двигает её повторно; правка между
  последним возвратом и фиксацией маркера не ставит маркер новой версии;
  `availability.changed` публикуется с `user_id`, `source="absence"`,
  `absence_id`, `epoch`; подписчик вызван без ошибки и не запускает
  второй возврат; legacy/manual-сценарий до cutover сохраняется.
- Ревью этапа: `docs/reviews/CODE-025-stage3.md`.

### Этап 4 — интерфейс, права, CSV

- RED: `tests/test_absence_views.py`.
- Страницы `/absences/`, форма, карточка, решения, настройки типов и сроков;
  меню; внешний CSS; 360 px; портальный виджет даты.
- Видимость FR-1044 и CSV FR-1045; права строк.
- Тесты: матрица ролей, день/неделя/месяц, фильтры, форма, карточка,
  отказ постороннему, CSV без причины/комментария, 360 px, меню; автор
  чужой pending/rejected/cancelled видит запись и после потери роли;
  сотрудник видит pending, созданную руководителем, хотя не автор и не
  согласующий.
- Ревью этапа: `docs/reviews/CODE-025-stage4.md`.

### Этап 5 — уведомления и хранение

- RED: `tests/test_absence_notify.py`, `tests/test_absence_retention.py`.
- Пять видов, `dispatch.create_once`, dedupe по записи/виду/получателю/
  версии; `access.changed`; внешний текст без типа/дат/причины.
- Задачи `purge_reasons` и `purge_history` в `config.cron`; настройки
  сроков; аудит без содержимого.
- Тесты: адресаты, смена руководителя, отмена с фактическим согласующим,
  повтор без дублей, post-commit, внешний текст, очистка и удаление,
  идемпотентность, 12/36 по умолчанию и изменение настроек; границы
  календарных месяцев — 31 января + 1, 29 февраля + 12, обычный день,
  ровно день срока; история короче срока текстов.
- Ревью этапа: `docs/reviews/CODE-025-stage5.md`.

### Этап 6 — браузеры, полный прогон, приёмка

- E2E `backend/tests/e2e/test_t25_absences.py` в Chromium, Firefox, Edge и
  Яндекс Браузере: отпуск сотрудника и согласование; больничный без
  согласования; создание руководителем с уходом выше; отказ с
  комментарием; CSV; 360 px. Минимум 6 сценариев на браузер.
- Полный серверный прогон: `systemd-run --user --unit=crm-full-025` с
  файлами `crm-work/slice025/full.status`, `full.log`, `full.exit`;
  общий замок БД `crm-work/../crm-work/slice025/test.lock` (flock) для
  всех прогонов на этой базе, не только тестов среза; при неожиданной
  регрессии — остановка и разбор, без перезапуска «на удачу».
- Черновик `specs/025-absences/acceptance.md` с таблицей FR → T → тест →
  пункт приёмки; отчёт `docs/reviews/ACCEPT-025.md` независимым ревьюером.
- Стенд: миграции `org 0003` и `core 0021`, `build web`/`nginx`,
  `up -d --force-recreate`; сброс — только по решению владельца.

## Проверка

| Пункт SPEC | Этап | Вид проверки | Тест |
|---|---|---|---|
| P1 типы | 1 | серверный | `test_absence_models.py` |
| P2 даты/366 | 1 | серверный | `test_absence_models.py` |
| P3 пересечения | 2 | серверный + гонки | `test_absence_service.py`, `test_absence_races.py` |
| P4 создатели | 2 | серверный | `test_absence_service.py` |
| P5 состояние при создании | 2 | серверный | `test_absence_service.py` |
| P6 согласующие | 2 | серверный | `test_absence_approvers.py` |
| P7 решение | 2 | серверный | `test_absence_service.py` |
| P8 видимость | 4 | серверный | `test_absence_views.py` |
| P9 CSV | 4 | серверный | `test_absence_views.py` |
| P10 переходы | 2 | серверный | `test_absence_service.py` |
| P11 отмена | 2 | серверный | `test_absence_service.py` |
| P12 активация/возврат | 3 | серверный + гонки | `test_absence_availability.py`, `test_absence_races.py` |
| P13 миграция | 1 | миграционный | `test_absence_migration.py` |
| P14 уведомления | 5 | серверный | `test_absence_notify.py` |
| P15 журнал/события | 2, 5 | серверный | `test_absence_service.py`, `test_absence_notify.py` |
| P16 меню/форма/360 | 4 | серверный + E2E | `test_absence_views.py`, `test_t25_absences.py` |
| P17 хранение | 5 | серверный | `test_absence_retention.py` |
| P18 1 000 записей | 4 | нагрузочный | `load/measure025` + `test_absence_queries.py` |
| P19 запрос занятости | 3 | серверный | `test_absence_availability.py` |
| P20 гонки | 2–3 | конкурентный | `test_absence_races.py` |
| P21 ПДн | 4–5 | серверный | `test_absence_views.py`, `test_absence_notify.py` |
| P22 каталог | 5 | серверный | `test_absence_notify.py` |
| P23 старые поля | 3 | серверный | `test_sd_012_*`, `test_absence_migration.py` |
| P24 360 px | 4 | E2E | `test_t25_absences.py` |
| P25 очистка/удаление | 5 | серверный | `test_absence_retention.py` |

Браузерные проекты: Chromium, Firefox, Edge, Яндекс Браузер; по 6
сценариев. Полный прогон — на общем замке БД, с `systemd-run` и
сохраняемыми `status/log/exit`.

## Риски и как их снимаем

- **Потеря старых отметок.** Первый перенос идёт до удаления полей,
  второй догон — в `core 0021` перед `RemoveField`; маркер и тест на копии.
- **Историческая доступность.** Совместимость гарантируется от даты
  миграции; это записано в SPEC и проверяется P13, а не выдаётся за
  тождественность.
- **Цикл блокировок Ticket/QueueRule.** Возврат идёт по одной заявке в
  отдельной транзакции, `QueueRule` не удерживается между заявками; тест
  с двумя соединениями: активация двух заявок против ручного снятия второй.
- **Двойной возврат заявок.** `return_ticket_from` проверяет ожидаемого
  ответственного после захвата; `release_applied_at` ставится после полного
  прохода, повтор догоняет остаток.
- **Старые пути недоступности.** Формы и POST убираются в этапе 3 вместе
  с удалением полей; список адресов и тестов — в отдельной таблице.
- **Шум уведомлений.** `create_once` с версией в `object_ref`,
  `still_relevant` отзывает устаревшую доставку; смена руководителя
  уведомляет только новых согласующих.
- **ПДн.** Тип/причина/комментарий не в журнале, событиях и внешних
  каналах; сроки — настройки; тест на CSV и внешний текст.
- **Производительность.** Пакетные запросы и протокол NFR-792/793;
  отдельный тест числа запросов.
- **Старые тесты.** Точные списки меню, каталога уведомлений, счётчиков,
  `stand_reset` и 14 вхождений `unavailable_*` обновляются осознанно,
  с сохранением поведения SPEC-012.
- **Стенд.** Миграции применяются без сброса; сброс — только по решению
  владельца; старые записи `unavailable_until` переносятся.

## Вне плана

- Срез 026 (схема структуры, рабочие отчёты, автосообщения).
- Декретный отпуск, прогул и «другое» как типы MVP.
- Учёт рабочего времени, табель, приказы, бухгалтерия.
- Повторяющиеся отсутствия, импорт, массовое создание.
- Расширение шаблонов `approvals`.
