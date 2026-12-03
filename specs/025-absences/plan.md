---
id: PLAN-025
вид: план
статус: черновик
версия: 1
зависит_от: SPEC-025, CONST, REF-MOD-COMPANY, SPEC-002, SPEC-012, SPEC-016
основан_на: SPEC-025 sha256:07911698b70e880ff88055590895a1693400dab21a2b6ff90f807930c8eb6c00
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
- `author` — FK `core.User` PROTECT related_name `+`;
- `reason` — `CharField(500, blank=True)`;
- `approver` — FK `core.User` SET_NULL null, related_name `+`;
- `decided_at` — DateTimeField null;
- `decision_comment` — `CharField(500, blank=True)`;
- `version` — PositiveIntegerField, по умолчанию 1;
- `migrated` — bool; `migrated_from_at` — DateTimeField null (метаданные
  старой отметки);
- `release_applied_at` — DateTimeField null;
- `created_at`, `updated_at`.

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
   - причина — `unavailable_note` (до 500), автор — `unavailable_by`,
     `migrated_from_at` — `unavailable_at`, `migrated=True`,
     `state=approved`, `type=unavailable`;
   - куски, покрывающие сегодня, получают `release_applied_at=NULL`;
   - маркер `AbsenceSettings.legacy_migrated_at`; повторный запуск ничего
     не делает.
3. `core 0021_remove_unavailability` — удаление четырёх полей; зависит от
   `org 0003_absences` (порядок в графе миграций задаётся вручную).
4. `org 0004_absence_permissions` не нужен: новых прав нет.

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
- `apply_activation(absence, *, today=None)` — возврат заявок, если запись
  согласована и покрывает сегодня; ставит `release_applied_at`.
- `reset_activation(absence, *, today=None)` — сброс отметки, если запись
  больше не покрывает сегодня.
- `purge_reasons(now=None)`, `purge_history(now=None)` — задачи хранения.
- `resync_pending(user_ids)` — пересчёт согласующих после `access.changed`.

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

### Точки расширения `org`

- `menu_items` — пункт «Отсутствия», `order 25` (между «Структурой» 20
  и «Календарём» 30), право `staff.view`.
- `notification_kinds` — пять видов (`org.absence_requested`,
  `org.absence_created`, `org.absence_decided`, `org.absence_changed`,
  `org.absence_cancelled`), `order 280–284`, модуль «Отсутствия».
- `audit_labels` — действия `absence.created/updated/cancelled/approved/
  rejected/migrated/purged`, поля и значения.
- `stand_reset` — удаление `Absence`, `AbsenceType`, `AbsenceSettings`
  и повторное создание типов/настроек.
- `access.changed` — подписчик `resync_pending`.

## Порядок блокировок

1. Advisory-ключ `org:absence:user:<user_id>` — **исключительный** для
   создания, правки, отмены и решения; для чтения не берётся.
2. Строка `Absence` — `select_for_update` после advisory-ключа.
3. Строки заявок в `return_ticket` — существующий порядок SPEC-012
   (сначала заявка, затем связанные строки).
4. Уведомления и события — после фиксации, вне блокировок.

Для решения и отмены: прочитать `pk`/`user_id` без блокировки, взять
advisory-ключ пользователя, затем `select_for_update` записи и проверить
`version`; несовпадение — `stale_version` без изменений. Один порядок
«пользователь → запись → заявки» исключает цикл с распределением заявок,
которое берёт заявку раньше.

## Протокол подсчёта запросов

- График за месяц: 1 запрос записей периода, 1 — типов, 1 — сотрудников
  для подписей; не больше 5 на страницу при любом числе записей.
- `unavailable_ids`: 1 запрос на набор сотрудников и дату.
- `busy_ranges`: 1 запрос отсутствий на окно; события календаря — прежний
  запрос SPEC-016.
- `eligible_approvers`: не больше 3 запросов — узлы сотрудника и цепочка,
  членства с пометками, пользователи; без запроса на узел.
- Экспорт CSV: тот же набор запросов, что график, без N+1.

## Этапы

### Этап 1 — модели, миграции, перенос, сброс стенда

- RED: тесты моделей и миграции `tests/test_absence_models.py`,
  `tests/test_absence_migration.py`.
- Модели `AbsenceType`, `Absence`, `AbsenceSettings`; миграция
  `org 0003_absences`; перенос по FR-1049; `core 0021`; данные типов.
- `stand_reset` чистит новые таблицы и создаёт типы/настройки.
- Тесты: типы, системный тип, ограничения дат, версия, настройки,
  перенос NULL/будущей/просроченной отметки, разбиение 366, маркер повтора,
  отсутствие чтения старых полей.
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
  на всех переходах; подписчик `availability.changed` не дублирует возврат.
- Задачи `org.tasks.sync_absences` (активация и догон) в `config.cron`.
- Тесты: pending не занят, approved занят, возврат при создании/подтверждении/
  правке/смене типа/переносе, будущее начало, догон, идемпотентность,
  сброс отметки, приватность планировщика.
- Ревью этапа: `docs/reviews/CODE-025-stage3.md`.

### Этап 4 — интерфейс, права, CSV

- RED: `tests/test_absence_views.py`.
- Страницы `/absences/`, форма, карточка, решения, настройки типов и сроков;
  меню; внешний CSS; 360 px; портальный виджет даты.
- Видимость FR-1044 и CSV FR-1045; права строк.
- Тесты: матрица ролей, день/неделя/месяц, фильтры, форма, карточка,
  отказ постороннему, CSV без причины/комментария, 360 px, меню.
- Ревью этапа: `docs/reviews/CODE-025-stage4.md`.

### Этап 5 — уведомления и хранение

- RED: `tests/test_absence_notify.py`, `tests/test_absence_retention.py`.
- Пять видов, `dispatch.create_once`, dedupe по записи/виду/получателю/
  версии; `access.changed`; внешний текст без типа/дат/причины.
- Задачи `purge_reasons` и `purge_history` в `config.cron`; настройки
  сроков; аудит без содержимого.
- Тесты: адресаты, смена руководителя, отмена с фактическим согласующим,
  повтор без дублей, post-commit, внешний текст, очистка и удаление,
  идемпотентность, 12/36 по умолчанию и изменение настроек.
- Ревью этапа: `docs/reviews/CODE-025-stage5.md`.

### Этап 6 — браузеры, полный прогон, приёмка

- E2E `backend/tests/e2e/test_t25_absences.py`: отпуск сотрудника,
  больничный, создание руководителем, согласование, отказ, перенос старой
  отметки, CSV, 360 px; 4 браузера.
- Полный серверный прогон `crm-work/slice025/full.log` под `systemd-run`.
- Черновик `specs/025-absences/acceptance.md` с таблицей FR → T → тест →
  пункт приёмки; отчёт `docs/reviews/ACCEPT-025.md` независимым ревьюером.
- Стенд: миграции `org 0003` и `core 0021`, `build web`/`nginx`,
  `up -d --force-recreate`; сброс — только по решению владельца.

## Проверка

| Требование SPEC | Этап | Тест |
|---|---|---|
| FR-1037, FR-1038 | 1 | `test_absence_models.py` |
| FR-1039, FR-1040, FR-1041, FR-1042, FR-1043, FR-1046, FR-1047 | 2 | `test_absence_approvers.py`, `test_absence_service.py`, `test_absence_races.py` |
| FR-1048, NFR-793 | 3 | `test_absence_availability.py`, `test_sd_012_*`, `test_calendar_planner.py` |
| FR-1044, FR-1045, FR-1052, NFR-798 | 4 | `test_absence_views.py` |
| FR-1050, FR-1051, FR-1053, NFR-795, NFR-796, NFR-799 | 5 | `test_absence_notify.py`, `test_absence_retention.py` |
| FR-1049, NFR-797 | 1 | `test_absence_migration.py` |
| NFR-792, NFR-794 | 2–3 | `test_absence_queries.py`, `test_absence_races.py` |
| Все P1…P25 | 6 | `test_t25_absences.py`, полный прогон |

## Риски и как их снимаем

- **Потеря старых отметок.** Перенос идёт до удаления полей, с маркером и
  тестом на копии; `core 0021` зависит от `org 0003`.
- **Историческая доступность.** Совместимость гарантируется от даты
  миграции; это записано в SPEC и проверяется P13, а не выдаётся за
  тождественность.
- **Гонки и циклы блокировок.** Единый порядок «пользователь → запись →
  заявки»; тесты обоих порядков решения/отмены и пересечений.
- **Двойной возврат заявок.** `release_applied_at` и идемпотентный
  `return_ticket`; повторный запуск задачи не двигает снятые заявки.
- **Шум уведомлений.** `create_once` и dedupe по версии; смена руководителя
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
