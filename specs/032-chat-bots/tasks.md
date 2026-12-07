---
id: TASKS-032
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-032
основан_на: PLAN-032 sha256:3ad6cdb5fa9fb1d3e9b198201cd0d55777b7453d7d8009e4e27b769b0acaace2
подпись: Максим | 2026-12-07T08:02+03:00 | sha256:a2f6d33d05829becb79335f8f72a36afd424ca609bd02dfbc728a18c63c04fda
---

# Задачи среза 032: чат-боты

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны с общей
базой — под замком `crm-work/slice032/test.lock`; долгие —
`systemd-run --user`. Сброс стенда — только по решению владельца. Секреты,
токены и ПДн в задачи и отчёты не попадают: в тексте только `***`.

## Этап 1. Модели, токен, адрес, права, меню

- [ ] T-32001 [code] Миграция `messenger 0006_chat_bots`: модели `Bot`,
  `BotChat`, `BotCommand`, `BotDelivery`; `Message.bot`, новое ограничение
  `messenger_message_author_chk` вместо `messenger_message_system_chk`,
  индексы и уникальности `(bot, chat)`, `(bot, name)`, `(bot, message)`,
  имя бота без учёта регистра — (FR-1168…FR-1170, FR-1174, FR-1179);
  `backend/tests/test_bots_models.py`.
- [ ] T-32002 [code] Миграция `core 0024_bots`: право `bots.manage`,
  выдача «Администратору портала», префиксы `/settings/bots/` и
  `/api/bots/` строки `messenger` в `PortalModule` — (FR-1180);
  тесты прав и реестра модулей.
- [ ] T-32003 [code] `services/bots.py`: создание, правка, смена токена,
  включение, выключение и мягкое удаление; токен 32 байта,
  `crypto.link_token_hash` + `crypto.encrypt`; проверка адреса `https`,
  порт 443, без учётных данных, все адреса хоста публичные — (FR-1168,
  FR-1176, FR-1179, NFR-848, NFR-849); `test_bots_access.py`.
- [ ] T-32004 [code] Меню «Чат-боты» (order 67) и страницы
  `/settings/bots/`, `/new/`, `/<id>/`, `token/`, `delete/`, `general/`;
  предупреждение о передаче текста и имени автора с обязательным
  подтверждением; 403 без права, 404 чужого — (FR-1179…FR-1181, FR-1184,
  NFR-854); `test_bots_pages.py`.
- [ ] T-32005 [code] Журнал `bot.created`, `bot.updated`, `bot.token_rotated`,
  `bot.enabled`, `bot.disabled`, `bot.deleted`, `bot.general_added/removed`;
  без токена, адреса с параметрами и текста — (FR-1185); тесты журнала.
- [ ] T-32019 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-032-stage1.md`.

## Этап 2. Участие, сообщения, упоминания, уведомления, поиск

- [ ] T-32006 [code] `services/messages.py`: общий путь создания,
  `send_as_bot` с проверкой текста, цитаты, вектора и живого кадра;
  запрет правки и удаления сообщений бота сотрудником — (FR-1170,
  FR-1177); `test_bots_messages.py`.
- [ ] T-32007 [code] Участие `BotChat`: личный диалог `pair_key =
  u<id>:b<id>` из «Написать», добавление в группу создателем, общий чат
  со страницы бота; удаление из чата прекращает доставку, история
  остаётся — (FR-1169, FR-1171, FR-1181); `test_bots_access.py`.
- [ ] T-32008 [code] `mentions`/`text`: маркер `@[b<id>]`, подсказка «@»
  с ботами чата, предел 20 по людям и ботам, вывод «Имя (бот)» без
  ссылки на сотрудника; вектор без маркеров — (FR-1172, FR-1183);
  `test_bots_mentions.py`.
- [ ] T-32009 [code] `page.chat_title` для личного диалога с ботом,
  строка сообщения с именем и пометкой «бот», состав группы и общего
  чата отдельной строкой; отправка выключенному боту блокируется —
  (FR-1170, FR-1171, FR-1184); `test_bots_pages.py`.
- [ ] T-32010 [code] `notify_rules` с автором-ботом, склейка с сообщениями
  ботов, поиск с левым соединением и именем бота; тесты уведомлений,
  склейки и выдачи — (FR-1170, FR-1182, FR-1183, NFR-851).
- [ ] T-32020 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-032-stage2.md`.

## Этап 3. Вебхук, API, повторы

- [ ] T-32011 [code] `services/bot_messages.py`: триггеры `private`,
  `mention`, `command`; одна доставка на сообщение, приоритет `command`;
  сообщения ботов и системные записи не доставляются — (FR-1172…FR-1174);
  `test_bots_delivery.py`.
- [ ] T-32012 [code] Отправка через `integrations.channel` без
  перенаправлений (предел чтения тела добавляется параметром `limit`),
  проверка адреса перед каждой попыткой, заголовки `X-Bot-Token` и
  `X-Bot-Delivery`, таймаут 10 секунд, тело ответа не более 64 КБ и не
  сохраняется — (FR-1175, FR-1176, NFR-846, NFR-853);
  `test_bots_delivery.py`.
- [ ] T-32013 [code] Состояния, аренда, повторы «сразу, 1 мин, 5 мин,
  15 мин, 1 ч», предел 24 часа, `bots_tick` каждые 30 секунд и
  `bots_retention` 30 дней — (FR-1174, FR-1184, FR-1186, NFR-847,
  NFR-852, NFR-856); тесты очереди и очистки.
- [ ] T-32014 [code] API `POST /api/bots/messages/`: Bearer-токен,
  активный бот, участие в чате, текст до 4 000, цитата, предел 60/мин,
  ответы 400/401/403/404/429, живой кадр не позднее 2 секунд —
  (FR-1177, NFR-850, NFR-855); `test_bots_api.py`.
- [ ] T-32015 [code] API `POST /api/bots/commands/` и
  `DELETE /api/bots/commands/<name>/`: имя `[a-z0-9_]{1,32}`, уникальность
  у бота, маршрут `/имя` только зарегистрировавшим — (FR-1173, FR-1178);
  `test_bots_api.py`.
- [ ] T-32021 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-032-stage3.md`.

## Этап 4. Стенд, E2E, точные списки, приёмка

- [ ] T-32016 [code] Точные списки: права 35 → 36, cron 44 → 46, меню
  администратора 34 → 35, `POINTS` 34, уведомления 66, `StoredFile` 11,
  `INSTALLED_APPS`, префиксы модуля; прогнать `test_permissions`,
  `test_org_permissions`, `test_extensions`, `tests/*_deploy.py` —
  (FR-1180).
- [ ] T-32017 [code] E2E: создание бота и показ токена; личный диалог и
  ответ через API; упоминание и команда в группе; 360 px —
  `backend/tests/e2e/test_t32_bots.py`; команды стенда под
  `E2E_STAND=1`.
- [ ] T-32018 [docs] Отчёты ревью этапов 1–3, отчёт приёмки
  `specs/032-chat-bots/acceptance.md`, HANDOFF, точные списки; полный
  прогон под замком и браузеры — (все FR и NFR).
- [ ] T-32022 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-032.md`.

## Матрица FR → задача → тест

| FR | Задача | Тест |
|---|---|---|
| FR-1168 | T-32001, T-32003, T-32004 | `test_bots_models`, `test_bots_access`, `test_bots_pages` |
| FR-1169 | T-32001, T-32007 | `test_bots_models`, `test_bots_access` |
| FR-1170 | T-32006, T-32009, T-32010 | `test_bots_messages`, `test_bots_pages` |
| FR-1171 | T-32007, T-32009 | `test_bots_access`, `test_bots_pages` |
| FR-1172 | T-32008, T-32011 | `test_bots_mentions`, `test_bots_delivery` |
| FR-1173 | T-32011, T-32015 | `test_bots_delivery`, `test_bots_api` |
| FR-1174 | T-32011, T-32013 | `test_bots_delivery` |
| FR-1175 | T-32012 | `test_bots_delivery` |
| FR-1176 | T-32003, T-32012 | `test_bots_access`, `test_bots_delivery` |
| FR-1177 | T-32006, T-32014 | `test_bots_messages`, `test_bots_api` |
| FR-1178 | T-32015 | `test_bots_api` |
| FR-1179 | T-32001, T-32003, T-32004 | `test_bots_models`, `test_bots_access`, `test_bots_pages` |
| FR-1180 | T-32002, T-32004, T-32016 | `test_bots_pages`, `test_extensions` |
| FR-1181 | T-32007, T-32009 | `test_bots_access`, `test_bots_pages` |
| FR-1182 | T-32010 | `test_bots_notify` |
| FR-1183 | T-32008, T-32010 | `test_bots_mentions`, `test_bots_search` |
| FR-1184 | T-32004, T-32009, T-32013 | `test_bots_pages`, `test_bots_delivery` |
| FR-1185 | T-32005 | `test_bots_audit` |
| FR-1186 | T-32013 | `test_bots_delivery` |
| NFR-846…856 | T-32003, T-32008, T-32012…T-32017 | тесты этапов 1–3 и E2E |