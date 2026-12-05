---
id: TASKS-028
вид: задачи
статус: черновик
версия: 1
зависит_от: PLAN-028
основан_на: PLAN-028 sha256:1d6be1e88539430d7137bdee5c9079d7d209c5ceff94e8aa2c555d5f93c49c7e
---

# Задачи среза 028: реакции, закрепления и «поделиться»

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под замком `crm-work/slice028/test.lock`, долгие —
`systemd-run --user` со статусом, логом и кодом выхода. Сброс стенда — по
решению владельца. Секреты и ПДн в задачи и отчёты не попадают.

Ворота ревью этапов пронумерованы в конце (T-28035…T-28039), чтобы не
переставлять номера исполняемых задач.

## Этап 1. Модели и службы

- [ ] T-28001 [code] `messenger 0003`: `MessageReaction`, `ChatPin`,
  `ChatPinnedMessage`; уникальности, индексы, `on_delete`, каскады —
  `backend/apps/messenger/models.py` — (FR-1107, FR-1110, FR-1111,
  FR-1118); тест `tests/test_messenger_reactions.py`.
- [ ] T-28002 [code] Служба реакций: `REACTIONS`, постановка/замена/снятие,
  проверка участия и живого сообщения, `counts_for` одним запросом,
  `people_for`; событие `reaction` после фиксации —
  `backend/apps/messenger/services/reactions.py` — (FR-1107…FR-1109);
  `tests/test_messenger_reactions.py`.
- [ ] T-28003 [code] Служба пинов: личный пин/открепление, порядок,
  личный пин сообщения, снятие, журнал без текста —
  `backend/apps/messenger/services/pins.py` — (FR-1110, FR-1111);
  `tests/test_messenger_pins.py`.
- [ ] T-28004 [code] SQL списка чатов: join `ChatPin`, порядок
  «закреплённые по времени, затем обычный», стабильность при равном
  времени — `backend/apps/messenger/services/chats.py:212` — (FR-1110,
  NFR-818); `tests/test_messenger_pins.py`.
- [ ] T-28005 [code] Служба пересылки: видимость, запрет «всем»,
  `recipients.parse(saved=…)`, аудитория до/после, добавление строк,
  уведомления только новым, журнал `feed.shared`, сброс счётчиков —
  `backend/apps/feed/services/share.py` — (FR-1113…FR-1116);
  `tests/test_feed_share.py`.
- [ ] T-28006 [code] Тесты границ: ядро не импортирует `feed`/`messenger`,
  `feed` не импортирует модели мессенджера, схема ленты не менялась,
  каскады удаления — `tests/test_messenger_pins.py`,
  `tests/test_feed_share.py` — (FR-1118, FR-1122, NFR-822).
- [ ] T-28035 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-028-stage1.md`.

## Этап 2. Реакции в интерфейсе

- [ ] T-28007 [code] RED: представление `POST messages/<id>/react/`,
  участие/403/404, ответ фрагментом сообщения — тест
  `tests/test_messenger_reactions.py` — (FR-1107…FR-1109).
- [ ] T-28008 [code] Панель реакций под сообщением: пять кнопок, числа,
  своя реакция, раскрытие имён, подписи, 360 px, клавиатура —
  `backend/templates/messenger/_reactions.html`,
  `backend/templates/messenger/_message.html` — (FR-1108, FR-1121).
- [ ] T-28009 [code] Живое событие `reaction`: `_variants` рисует
  сообщение с числами для роли зрителя, старый клиент игнорирует —
  `backend/apps/messenger/services/live.py:127` — (FR-1109, NFR-820).
- [ ] T-28036 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-028-stage2.md`.

## Этап 3. Закрепления

- [ ] T-28010 [code] Личный пин: представление toggle, фрагмент строки
  списка, порядок после нового сообщения, чужой пин не виден — тест
  `tests/test_messenger_pins.py` — (FR-1110, FR-1112).
- [ ] T-28011 [code] Пин сообщения: представления pin/unpin, полоса над
  перепиской с автором и переходом, замена, снятие, скрытие при
  недоступности — `backend/templates/messenger/_pinned.html` —
  (FR-1111, FR-1112).
- [ ] T-28012 [code] Журнал `messenger.pinned`/`unpinned` без текста,
  автоснятие при удалении сообщения, событие `pin`, русские названия
  в журнале — (FR-1111, FR-1120).
- [ ] T-28037 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-028-stage3.md`.

## Этап 4. «Поделиться»

- [ ] T-28013 [code] RED: представление `POST feed/<id>/share/`, права,
  запись «всем», пустой выбор, повтор без дублей — тест
  `tests/test_feed_share.py` — (FR-1113, FR-1114).
- [ ] T-28014 [code] Действие «Поделиться» в карточке и форма с выбором
  адресатов ленты, ошибки у формы, 360 px —
  `backend/templates/feed/_share.html`,
  `backend/templates/feed/card.html` — (FR-1113, FR-1117).
- [ ] T-28015 [code] Уведомления `feed.for_you` только новым, ссылка и
  объект, сброс счётчиков, журнал без текста, отсутствие новой карточки
  в ленте — (FR-1115, FR-1116).
- [ ] T-28038 [review] Независимое ревью этапа 4 —
  `docs/reviews/CODE-028-stage4.md`.

## Этап 5. Браузеры, полный прогон, приёмка

- [ ] T-28016 [code] E2E: реакция, личный пин, пин сообщения, пересылка,
  границы, 360 px — `backend/tests/e2e/test_t28_communication.py` —
  (FR-1119).
- [ ] T-28017 [code] `crm-work/slice028/browser/run-t28.sh <browser>`;
  Chromium, Firefox, Edge, Яндекс Браузер.
- [ ] T-28018 [code] Полный прогон backend под замком
  `crm-work/slice028/full-run.sh` через `systemd-run --user`; статус,
  лог, exit, разбор первичных логов — (FR-1122, NFR-817…823).
- [ ] T-28019 [docs] `specs/028-communication/acceptance.md`, HANDOFF,
  точные списки — (FR-1120).
- [ ] T-28039 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-028.md`.

## Матрица FR → задача → тест

| FR | Задачи | Тест |
|---|---|---|
| FR-1107 | T-28001, T-28002 | `test_messenger_reactions.py` |
| FR-1108 | T-28008 | `test_messenger_reactions.py`, E2E |
| FR-1109 | T-28002, T-28009 | `test_messenger_reactions.py` |
| FR-1110 | T-28001, T-28003, T-28004, T-28010 | `test_messenger_pins.py` |
| FR-1111 | T-28001, T-28003, T-28011, T-28012 | `test_messenger_pins.py` |
| FR-1112 | T-28007, T-28010, T-28011 | `test_messenger_pins.py` |
| FR-1113 | T-28005, T-28013, T-28014 | `test_feed_share.py` |
| FR-1114 | T-28005, T-28013 | `test_feed_share.py` |
| FR-1115 | T-28005, T-28015 | `test_feed_share.py` |
| FR-1116 | T-28005, T-28015 | `test_feed_share.py` |
| FR-1117 | T-28014 | E2E, 360 px |
| FR-1118 | T-28001, T-28006 | `test_messenger_pins.py` |
| FR-1119 | T-28016, T-28017 | E2E |
| FR-1120 | T-28012, T-28019 | тесты журнала и точных списков |
| FR-1121 | T-28008, T-28014 | E2E, 360 px |
| FR-1122 | T-28006, T-28018 | полный прогон |
| NFR-817 | T-28002 | `test_messenger_reactions.py` |
| NFR-818 | T-28004 | `test_messenger_pins.py` |
| NFR-819 | T-28005 | `test_feed_share.py` |
| NFR-820 | T-28009 | `test_messenger_reactions.py` |
| NFR-821 | T-28012, T-28015 | тесты журнала и событий |
| NFR-822 | T-28001, T-28006 | `test_messenger_pins.py` |
| NFR-823 | T-28008, T-28014, T-28017 | E2E, 360 px |