---
id: TASKS-041
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-041
основан_на: PLAN-041 sha256:9a1f8ca1da28fdb94c8619cb5299357dffb5967d6a4ae8ea2d7405851f3343ee
подпись: Максим | 2026-12-23T09:12+03:00 | sha256:f6272824c1398fa9d986ebc2d4137a4358a70f30e60be390116127730a2ed9f5
---

# Задачи среза 041

Этапы идут последовательно; следующий не начинается, пока предыдущий не закрыт
независимым ревью. Внутри этапа — RED → GREEN. Общие файлы — один автор за раз:
`calendar/models.py` и `migrations/0002` — T-41002, T-41007, T-41012 (новые
модели своего этапа, один автор в момент правки); `availability.py` — T-41008
и T-41013; `views/events.py`/формы события — T-41004. Прогоны с общей
базой — под `crm-work/slice041/test.lock`, долгие — `systemd-run --user`,
стенд не сбрасывать. Секреты в отчётах — `***`.

## Этап 1 — переговорные (CAP-55)

- [x] T-41001 [code] RED: право `rooms.manage` только у администратора;
  CRUD комнат и архив; выбор комнаты в событии; конфликт с активным событием
  и вхождением повтора; две одновременные брони; отмена освобождает;
  предупреждение вместимости; карточка комнаты без чужих названий —
  `backend/tests/test_calendar_rooms.py` — (FR-1276…1281, NFR-898, NFR-906).
- [x] T-41002 [code] Миграция `core 0026` (право `rooms.manage` администратору)
  и `calendar 0002` (модель `Room`, поле `Event.room`) —
  `backend/apps/core/migrations/0026_rooms_permission.py`,
  `backend/apps/calendar/models.py`,
  `backend/apps/calendar/migrations/0002_calendar_tails.py` — (FR-1276,
  FR-1277, FR-1299).
- [x] T-41003 [code] Служба комнат: CRUD, конфликт под блокировкой с
  повторами, занятость комнаты, проверка прав сервером —
  `backend/apps/calendar/services/rooms.py`, `services/access.py` — (FR-1276…1280).
- [x] T-41004 [code] Страницы и формы комнат (`/meetings/rooms/…`), выбор
  комнаты и предупреждение вместимости в форме события, без новых пунктов
  меню — `backend/apps/calendar/views/rooms.py`, `forms.py`, `views/events.py`,
  `urls.py`, `templates/calendar/` — (FR-1277, FR-1278, FR-1281).
- [ ] T-41005 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-041-stage1.md` — (FR-1276…1281, NFR-898).

## Этап 2 — публичная ссылка (CAP-108)

- [x] T-41006 [code] RED: выпуск/перевыпуск/отзыв (одна активная, срок ≤30
  дней), токен фрагментом/POST, hash+Fernet, `no-store`/`no-referrer`/
  `noindex`, лимиты 30/мин и 5/час + 3/сутки, слоты 14 дней с шагом 30 мин с
  отсутствиями, заявка на 30 минут, письмо подтверждения/отмены, подтверждение
  создаёт событие и уведомление, отмена владельцем письмом, истечение, ПДн и
  очистка почты, чужие ссылки — `backend/tests/test_calendar_public.py` —
  страница заявок владельца и отмена ожидающих (FR-1289), тема → описание
  события ≤300 (FR-1290), confirm/cancel фрагментом и POST —
  `backend/tests/test_calendar_public.py` — (FR-1282…1290, NFR-899, NFR-900,
  NFR-905).
- [x] T-41007 [code] Модели `PublicLink` и `PublicBooking` в `calendar 0002` —
  `backend/apps/calendar/models.py`,
  `backend/apps/calendar/migrations/0002_calendar_tails.py` — (FR-1282, FR-1287).
- [x] T-41008 [code] Служба ссылки и заявок: токены, лимиты, слоты, заявка,
  подтверждение/отмена/истечение, создание события, уведомление, очистка —
  `backend/apps/calendar/services/public_links.py`,
  `services/availability.py` — (FR-1283…1290).
- [x] T-41009 [code] Публичные страницы и маршруты (`/meetings/public/…`),
  форма записи, шаблоны писем гостю, вид уведомления
  `calendar.public_booking` — `views/public.py`, `urls.py`, `forms.py`,
  `templates/calendar/public/`, `notify_kinds.py`, `notify.py` — (FR-1283,
  FR-1285, FR-1286, FR-1288).
- [ ] T-41010 [review] Независимое ревью этапа 2 (безопасность, лимиты,
  ПДн, письма) — `docs/reviews/CODE-041-stage2.md` — (FR-1282…1290,
  NFR-899/900/905).

## Этап 3 — внешняя синхронизация (CAP-56)

- [ ] T-41011 [code] RED: CRUD подключения, ≤5 на сотрудника, пустой пароль
  сохраняет прежний, пароль SHA-256 + шифрованная копия и не показывается;
  SSRF (private/loopback/link-local), редирект, таймаут, >2 МБ, 401;
  ICS одиночные и DAILY/WEEKLY/MONTHLY с INTERVAL/UNTIL/COUNT, не-ICS —
  ошибка; замена интервалов на 31 день; занятость в планировщике и слотах;
  выключение/удаление убирает интервалы; увольнение отключает и удаляет;
  ручная кнопка (FR-1293); прежние интервалы сохраняются при ошибке (FR-1296);
  внешняя занятость не занимает комнату (FR-1295) —
  `backend/tests/test_calendar_external.py` — (FR-1291…1297, NFR-901…904).
- [ ] T-41012 [code] Модели `ExternalCalendar` и `ExternalBusy` —
  `backend/apps/calendar/models.py`,
  `backend/apps/calendar/migrations/0002_calendar_tails.py` — (FR-1291).
- [ ] T-41013 [code] Служба внешнего календаря: CRUD, SSRF-клиент, разбор ICS,
  замена интервалов, ошибки; учёт в `availability.busy` и публичных слотах —
  `backend/apps/calendar/services/external.py`, `services/availability.py`,
  `services/public_links.py` — (FR-1293…1297).
- [ ] T-41014 [code] Задание `external_calendars_tick` (`*/15 * * * *`),
  очистка просроченных заявок и почты в нём же, регистрация в cron (50);
  страницы подключения в `/meetings/…` без новых пунктов меню —
  `backend/apps/calendar/tasks.py` или существующий, `backend/config/cron.py`,
  `views/`, `forms.py`, `templates/calendar/` — (FR-1291, FR-1292, FR-1299).
- [ ] T-41015 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-041-stage3.md` — (FR-1291…1297, NFR-901…904).

## Этап 4 — приёмка

- [ ] T-41016 [arch] Браузер: комнаты, публичная страница, 360 px, подключение
  внешнего календаря; артефакты — `crm-work/slice041/browser/` — (FR-1276…1297,
  NFR-899, NFR-906).
- [ ] T-41017 [arch] Полный серверный прогон `systemd-run --user`, замер
  публичной страницы (p95 ≤500 мс, 50 посетителей) и SQL планировщика —
  `crm-work/slice041/full.*`, `crm-work/slice041/load/` — (NFR-899, NFR-904).
- [ ] T-41018 [code] Отчёт приёмки — `specs/041-calendar-tails/acceptance.md` —
  (все FR/NFR).
- [ ] T-41019 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-041.md` — (все).
- [ ] T-41020 [code] После приёмки — REF-CAP: CAP-55/56/108 → MVP, ворота и
  счётчики; отдельная подпись владельца — `docs/reference/capabilities.md` —
  (REF-CAP).

## Точные числа и границы

- После среза: права **38**, cron **50**, уведомления **67**, `POINTS` **35**,
  меню **37**, `StoredFile` **11**; миграции `calendar 0002` и `core 0026`.
- Не входят: OAuth, полный CalDAV, двусторонняя запись, показ внешних
  событий, ICS-экспорт, регистрация гостей, жёсткий лимит вместимости.
- Известное ограничение: перенос подтверждённой встречи владельцем не
  отправляет письмо гостю (вне SPEC-041); фиксируется в приёмке.
- Сброс стенда — только по решению владельца; секреты — `***`.