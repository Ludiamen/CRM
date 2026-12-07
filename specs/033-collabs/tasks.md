---
id: TASKS-033
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-033
основан_на: PLAN-033 sha256:8136eb3c5e58bc8fb21e9f55150cd81152e39f63a96861fa9393c0853e68140e
подпись: Максим | 2026-12-07T21:02+03:00 | sha256:f1ed192969ed40973de14424039c4d9df034ad1e3f1e4e4cf44f11096e54ed0b
---

# Задачи среза 033: коллабы с внешними гостями

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны с общей
базой — под замком `crm-work/slice033/test.lock`; долгие —
`systemd-run --user`. Сброс стенда — только по решению владельца. Секреты,
коды приглашений, пароли и ПДн в задачи и отчёты не попадают: в тексте только
`***`.

**2FA сотрудников не ослабляется.** Исключение только для гостей: отдельный
`/collab/login/`, который отклоняет сотрудника; обычный `/login/` и TOTP
сотрудников остаются прежними.

## Этап 1. Модели, права, модуль, доступ

- [ ] T-33001 [code] Миграция `collabs 0001_initial`: модели `Collab`,
  `CollabMember`, `CollabInvite`; связи `chat` OneToOne на `messenger.Chat`,
  `owner`, `user`, `invited_by`; ограничения `collabs_collab_title_uniq`,
  `collabs_member_uniq`, `collabs_collab_owner_uniq`, `collabs_member_role`,
  `collabs_invite_live_uniq`; индексы и мягкое удаление — (FR-1187, FR-1188,
  FR-1190); `backend/tests/test_collabs_models.py`.
- [ ] T-33002 [code] Миграция `core 0025_collabs`: `User.kind`
  (`employee`/`guest`, по умолчанию `employee`), ограничение и индекс; право
  `collabs.use` (36 → 37), выдача «Администратору портала»; строка
  `PortalModule` `collabs` с префиксом `/collab/`; гость без ролей и прав,
  восстановление пароля только сотрудникам — (FR-1189, FR-1200);
  `backend/tests/test_collabs_core_changes.py`.
- [ ] T-33003 [code] Миграции `tasks 0011_task_collab` и `disk 0003_collab`:
  `Task.collab` SET_NULL, индекс `(collab, status)`, проверка «не группа и
  коллаба вместе»; `Disk.kind=collab`, `Disk.collab`, ограничение
  `disk_kind_owner`, уникальность `disk_collab_uniq` — (FR-1194, FR-1195);
  `backend/tests/test_collabs_cross_apps.py`.
- [ ] T-33004 [code] `collabs/services/access.py` и
  `collabs/services/collabs.py`: роли владельца, модератора и участника;
  видимость списка и коллабы; создание коллабы с чатом и диском в одной
  транзакции; переименование с названием чата; мягкое удаление; обезличивание
  гостя; бюджет страницы и списка не более 10 запросов — (FR-1187, FR-1188,
  FR-1197, FR-1199, NFR-860, NFR-865);
  `backend/tests/test_collabs_access.py`.
- [ ] T-33005 [code] Сотруднические выборки `kind=employee`: справочник,
  карточка сотрудника, оргструктура, роли, участники групп, лента, поиск,
  подсказки, получатели уведомлений; гость не в «Общем чате», не в
  уведомлениях, в чате, задачах, диске и журнале подписан «Гость»;
  уведомления и напоминания задач только сотрудникам — (FR-1189, FR-1192,
  FR-1199, NFR-862);
  `backend/tests/test_collabs_staff_filters.py`.
- [ ] T-33006 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-033-stage1.md`.

## Этап 2. Вход гостя и изоляция

- [ ] T-33007 [code] `collabs/services/invites.py`, рендерер письма
  `collab.invitation` и шаблон: код 32 байта, SHA-256 + Fernet, срок 7 дней,
  одно живое приглашение на пару «коллаба, почта», имя нового гостя в
  `User.full_name`, повторное использование активного гостя, отказ для почты
  сотрудника и заблокированного или уволенного гостя, обновление гасит старый
  код, отзыв, письмо существующей почтовой службой; код не в журнале, очереди
  и `Referer`; отказ неотличим для
  просроченной, использованной и отозванной ссылки — (FR-1190, FR-1198,
  NFR-858, NFR-864, NFR-865); `backend/tests/test_collabs_invites.py`.
- [ ] T-33008 [code] Страницы приглашения: `GET /collab/join/` с кодом во
  фрагменте, `POST /collab/join/exchange/` телом, `GET/POST
  /collab/join/password/`; создание гостя `state=invited`, установка пароля по
  политике, `active`, членство и `ChatMember` в одной транзакции; почта
  сотрудника отклоняется — (FR-1189, FR-1190);
  `backend/tests/test_collabs_join.py`.
- [ ] T-33009 [code] `GET/POST /collab/login/`, `POST /collab/logout/` и
  `login.complete_guest`: почта и пароль, `kind=guest` и `state=active`,
  сессия 8 часов, блокировки и журнал как у сотрудников, TOTP не
  запрашивается; сотрудник на этой форме и гость на `/login/` получают общий
  отказ; 2FA сотрудников не меняется — (FR-1191, NFR-859);
  `backend/tests/test_collabs_guest_login.py`.
- [ ] T-33010 [code] `GuestIsolationMiddleware` в ядре и порядок `MIDDLEWARE`
  после аутентификации: гостю только `/collab`, `/collab/…`, `/static/`,
  `/media/`, `/health/`, остальное 404; `SessionGuardMiddleware` не применяет к
  гостю ограниченную сессию и срок пароля, но применяет бездействие и закрытие
  сессии; подмена адреса не открывает чужие разделы — (FR-1192, NFR-857,
  NFR-859); `backend/tests/test_collabs_isolation.py`.
- [ ] T-33011 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-033-stage2.md`.

## Этап 3. Чат, задачи, диск

- [ ] T-33012 [code] Жизненный цикл коллабы: `Chat(kind=group)` с названием
  коллабы, `ChatMember` владельца, `Disk(kind=collab)` при создании и
  `get_or_create` при открытии; переименование меняет название чата в той же
  транзакции; мягкое удаление закрывает состав чата, гасит приглашения и
  скрывает задачи и диск; чат коллабы не удаляется из мессенджера — (FR-1187,
  FR-1193, FR-1195, FR-1197, NFR-860);
  `backend/tests/test_collabs_lifecycle.py`.
- [ ] T-33013 [code] Участники и роли: добавление сотрудника из справочника,
  смена роли владельцем, исключение владельцем и модератором, выход участника;
  `CollabMember` и `ChatMember` меняются вместе; исключённому `left_at`,
  история остаётся; сессии гостя закрываются, при последней коллабе запись
  обезличивается; гость не приглашает и не меняет роли — (FR-1188, FR-1196,
  FR-1197, FR-1199); `backend/tests/test_collabs_members.py`.
- [ ] T-33014 [code] Чат коллабы: история, отправка через
  `messenger.services.messages.send`, удаление своего сообщения, подпись
  «Гость» для автора-гостя, непрочитанное в списке коллаб, не более 10
  запросов на страницу — (FR-1193, NFR-860);
  `backend/tests/test_collabs_chat.py`.
- [ ] T-33015 [code] Задачи: `Task.collab` в видимости, списке, создании и
  смене статуса; задача удалённой коллабы не видна; назначать можно любому
  участнику коллабы, включая гостя; задача без коллабы гостя не принимает;
  уведомления и напоминания только сотрудникам, имя гостя в них не уходит —
  (FR-1194, NFR-862); `backend/tests/test_collabs_tasks.py`.
- [ ] T-33016 [code] Диск коллабы: `storages.collab_for`, чтение и запись по
  членству, удалённая коллаба закрывает диск, загрузка до 100 МБ, выдача
  через `X-Accel-Redirect`, запрет публичных ссылок для диска коллабы;
  `client_max_body_size 105m` для
  `^/collab/[0-9]+/disk/upload/$` в `deploy/nginx.conf` и
  `deploy/nginx.prod.conf` — (FR-1195, NFR-861);
  `backend/tests/test_collabs_disk.py`.
- [ ] T-33017 [code] Журнал `collab.created`, `collab.renamed`,
  `collab.deleted`, `collab.member_added`, `collab.member_removed`,
  `collab.role_changed`, `collab.left`, `collab.invite_sent`,
  `collab.invite_reissued`, `collab.invite_revoked`, `collab.invite_accepted`,
  `collab.guest_login`, `collab.guest_anonymized`; подписи через
  `audit_labels`; без кода, пароля, почты и текста переписки — (FR-1198,
  NFR-863); `backend/tests/test_collabs_audit.py`.
- [ ] T-33018 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-033-stage3.md`.

## Этап 4. Стенд, E2E, точные списки, приёмка

- [ ] T-33019 [code] Точные списки: права 36 → 37, меню администратора
  35 → 36, cron 46, `POINTS` 34, уведомления 66, `StoredFile` 11,
  `INSTALLED_APPS` (`apps.collabs` после `apps.documents`), префикс
  `/collab/`, nginx 105m; прогнать `test_permissions`, `test_lists_seed`,
  `test_feed_seed`, `test_sd_access`, `test_sd_sla_core_changes`,
  `test_tasks_deploy`, `test_instructions_deploy`, `test_messenger_deploy`,
  `test_lists_access`, `test_tasks_core_changes`,
  `backend/tests/test_deploy_files.py` — (FR-1200);
  `backend/tests/test_collabs_deploy.py`.
- [ ] T-33020 [code] E2E: сотрудник создаёт коллабу; приглашает гостя и
  получает письмо; гость входит без 2FA и видит только свою коллабу; `/staff/`,
  `/search/`, `/feed/` и чужая коллаба — 404; чат, задача и файл видны
  участникам; исключение и мягкое удаление; 360 px — (все FR);
  `backend/tests/e2e/test_t33_collabs.py`; команды стенда под `E2E_STAND=1`.
- [ ] T-33021 [docs] Отчёты ревью этапов 1–3, отчёт приёмки
  `specs/033-collabs/acceptance.md`, HANDOFF, точные списки; полный прогон под
  замком `crm-work/slice033/test.lock`, браузеры
  chromium/firefox/edge/yandex — (все FR и NFR).
- [ ] T-33022 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-033.md`.

## Матрица FR → задача → тест

| FR | Задача | Тест |
|---|---|---|
| FR-1187 | T-33001, T-33004, T-33012 | `test_collabs_models`, `test_collabs_access`, `test_collabs_lifecycle` |
| FR-1188 | T-33001, T-33004, T-33013 | `test_collabs_models`, `test_collabs_access`, `test_collabs_members` |
| FR-1189 | T-33002, T-33005, T-33008, T-33009 | `test_collabs_core_changes`, `test_collabs_staff_filters`, `test_collabs_join`, `test_collabs_guest_login` |
| FR-1190 | T-33001, T-33007, T-33008 | `test_collabs_models`, `test_collabs_invites`, `test_collabs_join` |
| FR-1191 | T-33009 | `test_collabs_guest_login` |
| FR-1192 | T-33005, T-33010 | `test_collabs_staff_filters`, `test_collabs_isolation` |
| FR-1193 | T-33012, T-33014 | `test_collabs_lifecycle`, `test_collabs_chat` |
| FR-1194 | T-33003, T-33015 | `test_collabs_cross_apps`, `test_collabs_tasks` |
| FR-1195 | T-33003, T-33012, T-33016 | `test_collabs_cross_apps`, `test_collabs_lifecycle`, `test_collabs_disk` |
| FR-1196 | T-33013 | `test_collabs_members` |
| FR-1197 | T-33004, T-33012, T-33013 | `test_collabs_access`, `test_collabs_lifecycle`, `test_collabs_members` |
| FR-1198 | T-33007, T-33017 | `test_collabs_invites`, `test_collabs_audit` |
| FR-1199 | T-33004, T-33005, T-33013 | `test_collabs_access`, `test_collabs_staff_filters`, `test_collabs_members` |
| FR-1200 | T-33002, T-33019 | `test_collabs_core_changes`, `test_collabs_deploy` |

## Матрица NFR → задача → тест

| NFR | Задача | Тест |
|---|---|---|
| NFR-857 | T-33010, T-33020 | `test_collabs_isolation`, `test_t33_collabs` |
| NFR-858 | T-33007 | `test_collabs_invites` |
| NFR-859 | T-33009, T-33010 | `test_collabs_guest_login`, `test_collabs_isolation` |
| NFR-860 | T-33004, T-33012, T-33014 | `test_collabs_access`, `test_collabs_lifecycle`, `test_collabs_chat` |
| NFR-861 | T-33016 | `test_collabs_disk` |
| NFR-862 | T-33005, T-33015 | `test_collabs_staff_filters`, `test_collabs_tasks` |
| NFR-863 | T-33017 | `test_collabs_audit` |
| NFR-864 | T-33007 | `test_collabs_invites` |
| NFR-865 | T-33004, T-33007 | `test_collabs_access`, `test_collabs_invites` |