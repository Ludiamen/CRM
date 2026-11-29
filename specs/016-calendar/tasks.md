---
id: TASKS-016
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-016
основан_на: PLAN-016 sha256:ddf04eb5c4b4e4c0c751fed1c4e60e74df65466ce5d1d926715790ed3ab33b5a
подпись: Максим | 2026-11-28T20:08+03:00 | sha256:1baf90514e6bafc048f507bf02dcfa171068464fb4dcdaa8ef13d1fa5a13bfcb
---

# Задачи среза 016: Календарь, встречи, планёрки

Формат строки: `- [ ] T-NNNNN [P] [исполнитель] описание — файлы или тест — (FR-NNN / NFR-NNN)`.
`[P]` означает, что задача не правит общий файл соседней задачи и может идти параллельно.
Исполнители: `code` — код и тесты, `arch` — контракт, стенд, прогоны и сверка, `человек` — ручной проход.

## Правила выполнения

- Этапы идут последовательно: этап 2 начинается после T-16005, этап 3 — после T-16014, этап 4 — после
  T-16020, этап 5 — после T-16026, этап 6 — после T-16033, этап 7 — после T-16039. Внутри этапа — порядок
  номеров задач; последняя задача этапа — его ворота.
- Ворота этапа — зелёный поднабор из PLAN-016, «Тесты»; красные тесты будущих этапов остаются красными до
  своих задач. Если тест будущего этапа стал зелёным раньше задачи, реализация опередила план: задача
  переносится, результат не выдаётся за выполнение этапа.
- После каждого этапа — независимое ревью OpenAI `gpt-6.1-sol` (решение владельца 2026-11-28); следующий
  этап начинается после устранения находок.
- Один автор на общий файл: `backend/apps/calendar/models.py` и `migrations/0001` — T-16003;
  `backend/apps/core/migrations/0019_meetings_permission.py` — T-16002; `backend/apps/calendar/apps.py`,
  `menu.py`, `stand.py`, `urls.py` — T-16001 (T-16004, T-16013, T-16019, T-16024, T-16031 добавляют
  последовательно); `services/access.py`, `services/calendars.py` — T-16006; `services/events.py`,
  `events_bus.py` — T-16007 (T-16008, T-16011, T-16012, T-16020 дополняют последовательно);
  `services/participants.py` — T-16015 (T-16016, T-16020 дополняют); `services/recurrence.py` — T-16021
  (T-16022 дополняет); `services/availability.py` — T-16023 (T-16025 дополняет); `services/meetings.py` —
  T-16027 (T-16028, T-16029, T-16032 дополняют); `services/meeting_tasks.py` — T-16030;
  `notify_kinds.py`, `services/notify.py` — T-16017 (T-16018 дополняет); `audit_labels.py` — T-16011;
  шаблоны `backend/templates/calendar/**` — T-16034…T-16039 по этапам.
- Тесты одной базы — строго последовательно; красные тесты T-16005 запускаются по одному.
- Общие тестовые файлы создаёт T-16005: `test_calendar_calendars.py`, `test_calendar_access.py`,
  `test_calendar_events.py`, `test_calendar_time.py`, `test_calendar_cancel.py`, `test_calendar_recurrence.py`,
  `test_calendar_conflicts.py`, `test_calendar_participants.py`, `test_calendar_answers.py`,
  `test_calendar_planner.py`, `test_calendar_meetings.py`, `test_calendar_meeting_tasks.py`,
  `test_calendar_notify.py`, `test_calendar_journal.py`, `test_calendar_queries.py`,
  `test_calendar_views.py`, `test_calendar_migrations.py`, `test_calendar_org_usage.py`,
  `test_calendar_stand.py`. Последующие задачи правят код, а недостающие проверки своей задачи добавляют с
  отметкой в отчёте; чужие тестовые файлы не переписывают.
- Регрессия чужих срезов: `test_org_permissions`, `test_calendar`, `test_calendar_file`, `test_org_structure`, `test_tasks*`,
  `test_notify*` — T-16040; SQL-бюджет соседних досок не растёт.
- Данные стенда не сбрасываются; начальных событий и календарей нет. Секреты — только `***`; ПДн в тесты и
  отчёты не попадают, данные синтетические.
- Если владелец изменит ответы группы C, работа останавливается: SPEC-016, ADR-0023 и PLAN-016 правятся и
  подписываются заново, код по старым решениям не пишется.

## Этап 1 — каркас, модели, миграции и права

- [ ] T-16001 [P] [arch] Создать приложение `calendar`: `apps.py` с регистрацией точек, `menu.py` с пунктом
      «Встречи» (порядок 3, `/meetings/`), `urls.py` с пустым каркасом, `views/__init__.py`; добавить
      `apps.calendar` в `INSTALLED_APPS` и включить `apps.calendar.urls` в `backend/config/urls.py` —
      `backend/apps/calendar/`, `backend/config/settings.py`, `backend/config/urls.py` — (FR-897, FR-942)
- [ ] T-16002 [code] Право `meetings.manage` миграцией `core 0019_meetings_permission`, выдача встроенной
      роли «Администратор портала»; `calendar.manage` из `org 0002` не изменён и не продублирован —
      `backend/apps/core/migrations/0019_meetings_permission.py` — (FR-896, FR-944)
- [ ] T-16003 [code] Модели и миграция: `Calendar`, `Event`, `EventParticipant`, `Meeting`, `AgendaItem`,
      `ProtocolItem` с ограничениями и индексами `calendar_*`, без ручного `db_table`; `calendar 0001`
      зависит от `core 0019` — `backend/apps/calendar/models.py`,
      `backend/apps/calendar/migrations/0001_initial.py` — (FR-893, FR-901, FR-905, FR-907, FR-912, FR-924,
      FR-926, FR-929, FR-944)
- [ ] T-16004 [arch] Регистрации точек и заглушки: `menu_items`, `notification_kinds`, `audit_labels`,
      `stand_reset`, `unit_usage`; `notify_kinds.py` и `audit_labels.py` создаются пустыми наборами и
      наполняются в T-16011/T-16017; `stand.py` через `using("migrate")`; запрет удаления узла с событием —
      `backend/apps/calendar/apps.py`, `stand.py`, `units.py`, `notify_kinds.py`, `audit_labels.py` —
      (FR-899, FR-946)
- [ ] T-16005 [code] Тесты этапа 1 и красные контрактные тесты этапов 2–6 по трассировке SPEC-016:
      `test_calendar_migrations`, `test_calendar_org_usage`, `test_calendar_stand` зелёные после T-16002…T-16004;
      остальные файлы из «Правил выполнения» красные и падают по причине отсутствия реализации, а не синтаксиса —
      `backend/tests/` — (FR-893…947, NFR-754…759; ворота этапа 1)

## Этап 2 — календари, события, отмена, журнал и шина

- [ ] T-16006 [P] [code] Доступ и календари: `can_view_calendar`, `can_edit_calendar`, `can_view_event`,
      `can_edit_event`, `can_answer`; ленивое создание личного, узла и компании; аудитория из
      `subtree_member_ids` и `managed_units`; чтение конкретного события организатору, приглашённым и
      держателю права правки — `services/access.py`, `services/calendars.py`,
      `test_calendar_calendars.py`, `test_calendar_access.py` — (FR-893…895, FR-898, FR-900)
- [ ] T-16007 [P] [code] Создание события: проверки полей, времени 5 минут…24 часа в один московский день,
      «весь день», повтор и «до»; сохранение и журнал — `services/events.py`, `test_calendar_events.py`,
      `test_calendar_time.py` — (FR-901…904, FR-939)
- [ ] T-16008 [code] Правка с `revision`/409, сброс ответов при смене времени/даты/места/повтора, мягкая
      отмена с причиной и запретом правки отменённого — `services/events.py`, `test_calendar_events.py`,
      `test_calendar_cancel.py` — (FR-905, FR-911)
- [ ] T-16009 [code] Снимок узла при приглашении с фильтром `state` active/blocked; пустой узел —
      предупреждение; аудитория события узла и приглашённый извне — `services/participants.py`,
      `test_calendar_participants.py` — (FR-894, FR-910, FR-913)
- [ ] T-16010 [code] Предупреждение о пересечениях без блокировки: расчёт занятости приглашённых и текст
      «Не все приглашённые участники доступны…» — `services/availability.py` (функция пересечений),
      `test_calendar_conflicts.py` — (FR-906)
- [ ] T-16011 [code] Журнал: подписи `audit_labels`, записи создания, изменения, отмены без названий, места
      и участников — `audit_labels.py`, `test_calendar_journal.py` — (FR-939, FR-940)
- [ ] T-16012 [code] Шина: `calendar.event_created`, `calendar.event_changed`, `calendar.event_cancelled`
      с `calendar_event_id`, `revision`, `changed`, без состава; публикация после commit —
      `services/events_bus.py`, `test_calendar_events.py` — (FR-937, FR-938, FR-940)
- [ ] T-16013 [code] Страницы события: форма создания/правки, карточка с ответами и предупреждением о серии,
      отмена; проверки 403/404/409 — `views/events.py`, `forms.py`, `urls.py`, `test_calendar_views.py` —
      (FR-941, FR-909)
- [ ] T-16014 [arch] Ворота этапа 2: `test_calendar_calendars`, `access`, `events`, `time`, `cancel`,
      `conflicts`, `participants`, `journal`, `views` — без отказов — (FR-947; ворота этапа 2)

## Этап 3 — участники, ответы и уведомления

- [ ] T-16015 [P] [code] Приглашение: добавление сотрудников и узлов, без уволенных и приглашённых без
      входа, уникальность пары; явное повторное приглашение `declined` → `pending` —
      `services/participants.py`, `test_calendar_participants.py` — (FR-912, FR-913, FR-915)
- [ ] T-16016 [code] Ответы «Да/Нет/Возможно» с комментарием, время ответа, `answer_count`; отказ от серии;
      сброс ответов при изменении события — `services/participants.py`, `test_calendar_answers.py` —
      (FR-914…917)
- [ ] T-16017 [P] [code] Три вида уведомлений `calendar.invitation`, `calendar.changed`, `calendar.cancelled`
      в каталоге с настройками и внешним текстом без названия и состава — `notify_kinds.py`,
      `test_calendar_notify.py` — (FR-934…936)
- [ ] T-16018 [code] Черновики и прямая отправка получателям без действующего лица; `still_relevant` по
      видам: отмена уходит после отмены — `services/notify.py`, `test_calendar_notify.py` — (FR-935,
      FR-936, FR-940)
- [ ] T-16019 [code] Список «Приглашения» и ответ из карточки, адреса `/meetings/invitations/` и
      `/meetings/participants/<id>/answer/` — `views/invitations.py`, `urls.py`, шаблоны
      `calendar/invitations/` — (FR-941)
- [ ] T-16020 [arch] Ворота этапа 3: событие `calendar.invitation_answered`, журнал ответа без комментария,
      прогон `test_calendar_participants`, `answers`, `notify`, `journal` — (FR-918, FR-939)

## Этап 4 — повторы и планировщик занятости

- [ ] T-16021 [P] [code] Правило серии: `none`/`daily`/`weekly`/`monthly`, дата «до» включительно, пределы
      366 дней и 366 вхождений, ежемесячно без сдвига числа — `services/recurrence.py`,
      `test_calendar_recurrence.py` — (FR-907, FR-908)
- [ ] T-16022 [code] Вхождения в окне, all-day-серия, правка/отмена всей серии — `services/recurrence.py`,
      `services/events.py`, `test_calendar_recurrence.py`, `test_calendar_events.py` — (FR-903, FR-908,
      FR-909)
- [ ] T-16023 [P] [code] Занятость: `pending`/`accepted`/`maybe`, `declined` и отменённые не дают,
      недоступность целым днём, полуинтервалы, окно 31 день, без названий — `services/availability.py`,
      `test_calendar_planner.py` — (FR-919…922)
- [ ] T-16024 [code] Окно планировщика: страница/фрагмент, шаг получаса, ограничение окна, SQL-бюджет —
      `views/planner.py`, `urls.py`, `test_calendar_planner.py`, `test_calendar_queries.py` — (FR-922,
      FR-923, NFR-755)
- [ ] T-16025 [code] Предупреждение о занятости в форме и повторный расчёт при сохранении; проверка
      отсутствия названий в ответе — `forms.py`, `views/events.py`, `test_calendar_conflicts.py`,
      `test_calendar_planner.py` — (FR-906, FR-919)
- [ ] T-16026 [arch] Ворота этапа 4: `test_calendar_recurrence`, `planner`, `conflicts`, `queries` — без
      отказов — (FR-947, NFR-755; ворота этапа 4)

## Этап 5 — планёрки

- [ ] T-16027 [P] [code] Включение планёрки у события, состояния `preparation`/`ongoing`/`finished`,
      переходы организатором, отмена события закрывает планёрку, задачи остаются —
      `services/meetings.py`, `test_calendar_meetings.py`, `test_calendar_cancel.py` — (FR-924, FR-925,
      FR-933)
- [ ] T-16028 [code] Повестка: пункты, порядок и перестановка под блокировкой, ответственный и срок,
      закрытие правки после завершения — `services/meetings.py`, `test_calendar_meetings.py` — (FR-926,
      FR-927)
- [ ] T-16029 [code] Протокол: пункты, «вне повестки», порядок, закрытие правки после завершения и
      возобновления — `services/meetings.py`, `test_calendar_meetings.py` — (FR-929, FR-930)
- [ ] T-16030 [code] «Сделать задачей»: `tasks.services.tasks.create`, обычная проверка исполнителя,
      `select_for_update()` по `AgendaItem`, идемпотентность и `task_number` — `services/meeting_tasks.py`,
      `test_calendar_meeting_tasks.py` — (FR-928, FR-932)
- [ ] T-16031 [code] Страница планёрки и фрагменты: состояние, повестка, протокол, права организатора и
      участника — `views/meetings.py`, `urls.py`, шаблоны `calendar/meetings/` — (FR-931, FR-941)
- [ ] T-16032 [code] Видимость и права планёрки: участник читает повестку и протокол, кнопок правки и
      создания задачи нет; отменённое событие — только чтение — `services/meetings.py`,
      `test_calendar_meetings.py`, `test_calendar_access.py` — (FR-931, FR-933)
- [ ] T-16033 [arch] Ворота этапа 5: `test_calendar_meetings`, `meeting_tasks`, `cancel`, `access` — без
      отказов — (FR-947; ворота этапа 5)

## Этап 6 — интерфейс, 360 px и доступность

- [ ] T-16034 [P] [code] Сетка месяца: семь колонок, события, переключатель «Месяц/Неделя», список
      календарей — `views/grid.py`, шаблоны `calendar/grid/` — (FR-941)
- [ ] T-16035 [code] Неделя и панель выбранного дня, пустые состояния — `views/grid.py`, шаблоны
      `calendar/grid/` — (FR-941, UX-13)
- [ ] T-16036 [code] Форма и карточка события: подписи полей, повтор и предупреждение о серии, занятость —
      шаблоны `calendar/events/` — (FR-909, FR-941)
- [ ] T-16037 [code] Страница планёрки и список приглашений: раскладка, кнопки, ответы — шаблоны
      `calendar/meetings/`, `calendar/invitations/` — (FR-941)
- [ ] T-16038 [code] 360×640 без горизонтальной прокрутки, видимый фокус, клавиатурный обход, подписи и
      `aria-label` — шаблоны, `test_calendar_views.py`, e2e `test_t16_mobile.py` — (FR-943, NFR-758)
- [ ] T-16039 [arch] Ворота этапа 6: e2e `test_t16_calendar` (создание события, приглашение, ответ,
      планёрка, протокол) и `test_t16_mobile` — без отказов — (FR-941…947; ворота этапа 6)

## Этап 7 — приёмка, браузеры, нагрузка и полный прогон

- [ ] T-16040 [arch] Серверные тесты среза целиком, SQL-бюджеты `test_calendar_queries`, регрессия
      `test_org_permissions`, `test_calendar`, `test_calendar_file`, `test_org_structure`, `test_tasks*`,
      `test_notify*` — (FR-947, NFR-755)
- [ ] T-16041 [arch] Гонки: 20 параллельных правок — одно сохранение и 409; 20 ответов; 20 «Сделать
      задачей» — одна задача — (NFR-757)
- [ ] T-16042 [arch] Браузеры Chromium, Firefox, Edge, Яндекс: сценарий среза, включая 360 px и
      клавиатуру — `crm-work/slice016/browser/` — (FR-943, NFR-758)
- [ ] T-16043 [arch] Нагрузка NFR-754…756: стенд среза 015, PostgreSQL 17, профиль `dev`, 100 пользователей,
      6 минут, прогрев 1 минута; p95 500/400/300 мс, ошибки <1% — `crm-work/slice016/load/` — (NFR-754…756)
- [ ] T-16044 [arch] Финальный полный прогон в рабочий день, отчёт приёмки `docs/reviews/TASKS-016.md` и
      HANDOFF — (FR-947, NFR-759)
- [ ] T-16045 [человек] Ручной проход владельца по чек-листу: создание события, приглашение, ответ, серия,
      планёрка, задача из пункта, протокол — `crm-work/slice016/manual/checklist.md` — (FR-941…947; приёмка)

## Трассировка задач к требованиям

| Требования | Задачи |
|---|---|
| FR-893…900 | T-16003, T-16006, T-16009, T-16004 |
| FR-901…911 | T-16003, T-16007, T-16008, T-16009, T-16010, T-16021, T-16022 |
| FR-912…918 | T-16003, T-16009, T-16015, T-16016, T-16020 |
| FR-919…923 | T-16023, T-16024, T-16025 |
| FR-924…933 | T-16003, T-16027, T-16028, T-16029, T-16030, T-16031, T-16032 |
| FR-896, FR-944 | T-16002, T-16003 |
| FR-897, FR-942 | T-16001 |
| FR-946 | T-16004 |
| FR-934…940 | T-16011, T-16012, T-16017, T-16018, T-16020 |
| FR-941…947 | T-16001, T-16003, T-16004, T-16013, T-16019, T-16024, T-16031, T-16034…T-16039, T-16040, T-16044 |
| NFR-754…756 | T-16021, T-16023, T-16024, T-16040, T-16043 |
| NFR-757 | T-16008, T-16030, T-16041 |
| NFR-758 | T-16038, T-16042 |
| NFR-759 | T-16011, T-16012, T-16018, T-16044 |
