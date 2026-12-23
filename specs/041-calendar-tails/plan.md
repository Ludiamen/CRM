---
id: PLAN-041
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-041, ADR-0041, SPEC-016, SPEC-002, SPEC-004, SPEC-039, CONST, TGT-NFR
основан_на: SPEC-041 sha256:86fa9e0fda01506a3a0927be9ec76bbe2d101d7a283a750e972fd0f8650f8c1f
подпись: Максим | 2026-12-23T09:12+03:00 | sha256:9a1f8ca1da28fdb94c8619cb5299357dffb5967d6a4ae8ea2d7405851f3343ee
подпись: Максим | 2026-12-23T21:42+03:00 | sha256:3256a209bbb3a78a00bee4ce2f07693c162bbdcacff0925afda495eca8408e3d
---

# План среза 041: календарные хвосты

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | Всё в `apps.calendar`; ядро получает право и реестр почты точками расширения | нет |
| настройка-без-кода | Комнаты, ссылки и подключения — данные; код не меняется | нет |
| права и минимум доступа | Новое `rooms.manage` только администратору; ссылки и синхронизация — только свой календарь | нет |
| аудит-изменений | Комнаты, ссылки, брони и подключения — `audit.record`; системные — без автора | нет |
| пдн-152фз | Почта гостя шифруется и удаляется после окончания/отмены; внешние события — только интервалы | нет |
| секреты-в-коде | Пароль внешнего календаря — SHA-256 + Fernet; токены — hash/Fernet; `***` в отчётах | нет |
| секреты-в-url | Токен ссылки — только фрагмент и тело POST; не в пути, логах, Referer | нет |
| sql-только-параметры | ORM, без сырого SQL | нет |
| стек | Django 5.2, PostgreSQL, RQ, stdlib `urllib`; новых пакетов нет | нет |
| тест-на-требование | Каждый FR-1276…1300 и NFR-898…906 — тест, замер или артефакт | нет |
| один автор на файл | Общие файлы закреплены за задачами | нет |

## Технический контекст

- Календарь 016: `backend/apps/calendar/models.py` (`Calendar`, `Event`,
  `EventParticipant`, `Meeting`), `services/availability.py:32` (`busy`),
  `services/recurrence.py`, `services/access.py`, `views/planner.py`,
  `views/events.py`, `urls.py`, `templates/calendar/`.
- Занятость и права: `access.can_edit_calendar`, `can_view_event`,
  `can_manage_event`; уведомления — `calendar/notify.py`,
  `notify_kinds.py`; почта — `core`/`notify` `send_rendered` и реестр
  `mail_renderers` (срез 004).
- Право `meetings.manage` уже есть; следующая миграция `core 0026` (право
  `rooms.manage`), следующая миграция календаря — `calendar 0002`.
- Образцы публичной ссылки — диск 031 (фрагмент, hash+Fernet, `no-store`,
  `no-referrer`, `noindex`, лимит 30/мин); SSRF — `apps/messenger/services/bots.py:60-70`;
  секреты — `crypto.encrypt`, `crypto.link_token_hash`.
- `config/cron.py`: 49 заданий; новое `external_calendars_tick` станет 50-м
  (`*/15 * * * *`, maintenance). Очистка просроченных заявок и почты —
  внутри этого задания и при открытии/записи, без нового cron.
- Страницы комнат — внутри `/meetings/rooms/…`; новых пунктов меню нет,
  меню остаётся 37.

## Модель данных (миграция `calendar 0002`, только добавление)

- **`Room`**: `name` 1…150, `capacity` 1…1000, `place` ≤255, `equipment`
  ≤1000, `archived` bool, `created_at`/`updated_at`.
- **`Event.room`**: FK `Room` PROTECT, null/blank.
- **`PublicLink`**: `owner` FK User, `token_hash` unique,
  `token_encrypted`, `expires_at`, `revoked_at`, `created_at`; один активный
  на владельца обеспечивается службой.
- **`PublicBooking`**: `link` FK CASCADE, `start_at`, `end_at`,
  `name` ≤150, `email_encrypted`, `topic` ≤500, `state`
  (pending/confirmed/cancelled/expired), `confirm_hash`, `cancel_hash`,
  `expires_at` (30 мин), `event` FK SET_NULL, `created_at`.
- **`ExternalCalendar`**: `owner` FK, `url`, `username`,
  `password_hash`, `password_encrypted`, `enabled`, `last_sync_at`,
  `last_error`, `created_at`/`updated_at`; ≤5 на сотрудника.
- **`ExternalBusy`**: `calendar` FK CASCADE, `start_at`, `end_at`; индекс
  `(calendar, start_at)`, окно 31 день.
- Право `rooms.manage` — data-миграция `core 0026`, выдача только
  «Администратору портала». Новый вид уведомления
  `calendar.public_booking` — `notify_kinds.py` (66 → 67).

## Контракты

- **Комната:** пересечение активных событий (включая вхождения повторов) под
  `select_for_update` строки комнаты; архивная/чужая комната — ошибка формы.
- **Публичная ссылка:** `GET /meetings/public/` (страница-оболочка), токен из
  фрагмента → `POST /meetings/public/open/` (30/мин IP); слоты и отправка —
  `POST /meetings/public/slots/`, `/submit/` (5/час IP, 3/сутки почта);
  подтверждение/отмена — страницы-оболочки `/meetings/public/confirm/` и
  `/cancel/`, токен из фрагмента `#<token>` уходит только телом POST и
  сверяется по хэшу (в пути токена нет); ответы `no-store`, `no-referrer`,
  `noindex`.
- **Слоты:** Пн–Пт 09:00–18:00 МСК, шаг 30 мин, 14 дней; занятость —
  `availability.busy` + внешние интервалы + отсутствия; владельцу не
  показываются чужие данные.
- **Почта:** письма гостю (подтверждение, отмена) — через `send_rendered` и
  новые шаблоны-рендереры; токены в письме одноразовые, в базе хэш и шифрованная копия (расшифровывает только рендерер письма).
- **Внешний календарь:** HTTPS, без редиректов, SSRF-проверка, таймаут 10 с,
  ≤2 МБ; разбор ICS (одиночные и DAILY/WEEKLY/MONTHLY с INTERVAL и
  UNTIL/COUNT); не-ICS — ошибка разбора; замена `ExternalBusy` одной
  транзакцией.

## Изменения по файлам

### Backend

1. `backend/apps/calendar/models.py`, `migrations/0002_calendar_tails.py` —
   новые модели и поле события; `backend/apps/core/migrations/0026_rooms_permission.py`
   — право `rooms.manage`.
2. `backend/apps/calendar/services/rooms.py` — CRUD комнат, выбор для формы,
   проверка конфликта с повторами и блокировкой, занятость комнаты.
3. `backend/apps/calendar/services/availability.py` — добавить внешние
   интервалы и публичный расчёт слотов без имён; `services/recurrence.py`
   используется для вхождений при конфликте.
4. `backend/apps/calendar/services/public_links.py` — выпуск/отзыв ссылки,
   токены, лимиты, слоты, заявки, подтверждение/отмена, очистка почты,
   создание события и уведомления.
5. `backend/apps/calendar/views/public.py`, `views/rooms.py`, маршруты
   `urls.py`, шаблоны `templates/calendar/{rooms,public,...}` — без новых
   пунктов меню.
6. `backend/apps/calendar/forms.py`, `views/events.py`, шаблоны события —
   выбор комнаты и предупреждение о вместимости.
7. `backend/apps/calendar/services/external.py` — CRUD подключения, SSRF,
   загрузка и разбор ICS, замена интервалов, ошибки.
8. `backend/apps/calendar/tasks.py` (или существующий) —
   `external_calendars_tick` + очистка просроченных заявок и почты;
   `backend/config/cron.py` — регистрация, cron 50.
9. `backend/apps/calendar/notify_kinds.py`, `notify.py`, `mail_renderers`
   (или `apps/notify` рендереры писем гостю) — вид уведомления и письма.
10. `backend/apps/calendar/audit_labels.py`, `menu.py` — подписи; нового
    пункта меню нет.

### Тесты

11. `tests/test_calendar_rooms.py` — CRUD, право, конфликт, повтор, гонка,
    отмена, архив, 360 px-разметка, предупреждение вместимости.
12. `tests/test_calendar_public.py` — выпуск/отзыв, фрагмент/POST, hash,
    no-store/no-referrer/noindex, лимиты, слоты с отсутствиями и внешней
    занятостью, заявка/подтверждение/отмена/истечение, письмо при отмене
    владельцем, очистка почты, ПДн.
13. `tests/test_calendar_external.py` — CRUD, SSRF (private/redirect/размер/
    таймаут), 401, ICS простые повторы/не-ICS, замена интервалов, влияние на
    планировщик и слоты, выключение/удаление, шифрование пароля.
14. Регрессии: `tests/test_calendar*.py` среза 016, гейты чисел
    (`test_permissions`, `test_extend*`, deploy-счётчики cron 50 и
    уведомлений 67, меню 37), полный прогон.

## Порядок этапов

1. **Переговорные.** Модели `Room`, `Event.room`, `core 0026`, служба,
   формы/страницы, тесты RED → GREEN. Ревью, коммит.
2. **Публичная ссылка.** Модели `PublicLink`/`PublicBooking`, служба, письма,
   уведомление, публичные страницы, тесты безопасности и ПДн. Ревью, коммит.
3. **Внешняя синхронизация.** `ExternalCalendar`/`ExternalBusy`, SSRF/ICS,
   задание и cron, страницы, тесты. Ревью, коммит.
4. **Приёмка.** Полный прогон, ворота, браузер (360 px, публичная страница),
   `acceptance.md`, ревью приёмки. После приёмки — REF-CAP: CAP-55/56/108 →
   MVP отдельной подписью владельца.

Общий файл — один автор за раз: `models.py`/`0002` — этап 1 (новые модели
добавляются в свои этапы одним автором), `availability.py` — этап 2/3
последовательно, `views/events.py` — этап 1. Долгие прогоны — `systemd-run
--user`; тесты с общей базой — под `crm-work/slice041/test.lock`; стенд не
сбрасывать.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1276…1281 | `test_calendar_rooms.py` (право, конфликт, гонка, повтор, архив, отмена, вместимость) |
| FR-1282…1290 | `test_calendar_public.py` (токен и confirm/cancel фрагментом/POST, лимиты, слоты, заявка, письма, ПДн, отмена владельцем, страница заявок владельца FR-1289, тема → описание ≤300 FR-1290) |
| FR-1291…1297 | `test_calendar_external.py` (SSRF, ICS, RRULE, ручная кнопка FR-1293, сохранение интервалов при ошибке FR-1296, негатив «внешняя занятость не занимает комнату» FR-1295, секреты) |
| FR-1298…1300 | гейты прав/чисел, тесты секретов и логов |
| NFR-898 | тест гонки двух броней |
| NFR-899 | браузер 360 px, замер публичной страницы |
| NFR-900 | тесты лимитов и отсутствия токена в журнале |
| NFR-901 | тесты SSRF/редиректов/размера/таймаута |
| NFR-902 | тест шифрования и логов |
| NFR-903 | тест ошибок одного календаря и времени |
| NFR-904 | тест числа SQL планировщика/слотов |
| NFR-905 | тест очистки почты и заявок |
| NFR-906 | полный прогон, миграции, 360 px |

Дополнительно: `python3 tools/sdd.py проверить`, `tools` — 176 OK, полный
pytest на PostgreSQL.

## Замечания ревью, учтённые в плане

- Очистка просроченных заявок и почты после окончания встречи — внутри
  `external_calendars_tick` и при открытии/записи; новый cron не вводится.
- Страницы комнат — `/meetings/rooms/…`; новых пунктов меню нет (меню 37).
- Приёмочные пункты: предупреждение вместимости (FR-1281), RRULE и не-ICS
  (FR-1294), перенос подтверждённой встречи гостю не пишется (известное
  ограничение вне SPEC-041, фиксируется в приёмке).

## Риски

- **Объём три в одном** — высокий — этапы с ревью и полный прогон.
- **Публичная поверхность** — высокий — токен вне URL, лимиты, no-store,
  тесты безопасности; без раскрытия чужих событий.
- **ICS-разбор** — средний — только простые повторы, не-ICS/сложное — ошибка
  без поломки портала; тесты на фикстурах.
- **Гонка броней комнаты** — средний — блокировка строки комнаты и тест.
- **SSRF** — средний — проверка адреса и редиректов, таймаут, размер.

## Точные числа после среза

Права **38** (`rooms.manage`), cron **50** (`external_calendars_tick`),
уведомления **67** (`calendar.public_booking`), `POINTS` **35**, меню **37**,
`StoredFile` **11**; миграции `calendar 0002` и `core 0026`.