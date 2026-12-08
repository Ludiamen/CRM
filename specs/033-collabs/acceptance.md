---
id: ACCEPT-033
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-033, PLAN-033, TASKS-033
---

# Приёмка среза 033: коллабы с внешними гостями

Решение владельца 2026-12-08: **принять срез 033**.

Полный прогон и E2E выполнены; ревью `ACCEPT-033` — годен, блокеров нет.
браузеры остаются за оркестратором (T-33021) и независимым ревьюером
(T-33022). Этапы 1–3 приняты; ниже — объём среза, точные списки, покрытие
требований и целевые проверки.

## Что сделано

- Новое приложение `apps.collabs`: `Collab` (название, описание, владелец,
  мягкое удаление), `CollabMember` (владелец, модератор, участник),
  `CollabInvite` (почта, гость, роль, автор, хэш и Fernet-копия кода, срок
  7 дней, одноразовость).
- Миграции `collabs 0001_initial`, `core 0025_collabs` (`User.kind`,
  `collabs.use`, строка `PortalModule`), `tasks 0011_task_collab`
  (`Task.collab`), `disk 0003_collab` (`Disk.kind=collab`, `Disk.collab`).
- Гость — `core.User(kind=guest)` без ролей и 2FA; активируется после пароля по
  ссылке; отдельный вход `/collab/login/`; сессия 8 часов; блокировки попыток
  и IP как у сотрудников.
- `GuestIsolationMiddleware`: гость видит только `/collab/…`, `/static/`,
  `/media/`, `/health/`; остальные страницы — 404.
- Чат коллабы — `Chat(kind=group)` с синхронным названием и составом; задачи —
  `Task.collab`; диск — `Disk(kind=collab)` с загрузкой до 100 МБ, антивирусом
  и выдачей через `X-Accel-Redirect`.
- Жизненный цикл и журнал `collab.*`: создание, переименование, удаление,
  роли, приглашение, принятие, исключение и вход гостя; без кода, пароля,
  почты и текста переписки.
- ПДн гостя минимизированы; при исключении из последней коллабы и удалении
  коллабы запись обезличивается (`full_name` — «Гость», `state=dismissed`),
  строка остаётся ради `PROTECT`-ссылок сообщений и задач.

## Точные списки

- Права: **36 → 37** (`collabs.use`, «Создавать коллабы и приглашать гостей»,
  выдано «Администратору портала»).
- Пункты меню администратора: **35 → 36**, пункт «Коллабы» (`/collab/`,
  `icons/people.html`, `order` 5, право `collabs.use`).
- Модуль реестра: `collabs` («Коллабы», порядок 5, не системный, префикс
  `/collab/`).
- Задачи cron: **46** без изменений.
- Точки расширения: **34** без изменений.
- Виды уведомлений: **66** без изменений; гостю уведомления не адресуются.
- Назначения `StoredFile`: **11** без изменений.
- `INSTALLED_APPS`: `apps.collabs` сразу после `apps.documents`; маршруты
  подключены в `backend/config/urls.py` под `apps.is_installed`.
- Nginx: `client_max_body_size 105m` в `location ~ ^/collab/[0-9]+/disk/upload/$`
  в `deploy/nginx.conf` и `deploy/nginx.prod.conf`.

## Покрытие требований

| Требование | Где проверено |
|---|---|
| FR-1187 | `test_collabs_models`, `test_collabs_access`, `test_collabs_lifecycle` |
| FR-1188 | `test_collabs_models`, `test_collabs_access`, `test_collabs_members` |
| FR-1189 | `test_collabs_core_changes`, `test_collabs_staff_filters`, `test_collabs_join`, `test_collabs_guest_login` |
| FR-1190 | `test_collabs_models`, `test_collabs_invites`, `test_collabs_join` |
| FR-1191 | `test_collabs_guest_login` |
| FR-1192 | `test_collabs_staff_filters`, `test_collabs_isolation` |
| FR-1193 | `test_collabs_lifecycle`, `test_collabs_chat` |
| FR-1194 | `test_collabs_cross_apps`, `test_collabs_tasks` |
| FR-1195 | `test_collabs_cross_apps`, `test_collabs_lifecycle`, `test_collabs_disk` |
| FR-1196 | `test_collabs_members` |
| FR-1197 | `test_collabs_access`, `test_collabs_lifecycle`, `test_collabs_members` |
| FR-1198 | `test_collabs_invites`, `test_collabs_audit` |
| FR-1199 | `test_collabs_access`, `test_collabs_staff_filters`, `test_collabs_members` |
| FR-1200 | `test_collabs_core_changes`, `test_collabs_deploy` |
| NFR-857 | `test_collabs_isolation`, E2E `test_t33_collabs.py` |
| NFR-858 | `test_collabs_invites` |
| NFR-859 | `test_collabs_guest_login`, `test_collabs_isolation`, E2E `test_t33_collabs.py` |
| NFR-860 | `test_collabs_access`, `test_collabs_lifecycle`, `test_collabs_chat` |
| NFR-861 | `test_collabs_disk` |
| NFR-862 | `test_collabs_staff_filters`, `test_collabs_tasks` |
| NFR-863 | `test_collabs_audit` |
| NFR-864 | `test_collabs_invites` |
| NFR-865 | `test_collabs_access`, `test_collabs_invites` |

## Точные тесты среза

Целевой прогон (без полного прогона):

```
tests/test_permissions.py tests/test_lists_seed.py tests/test_feed_seed.py
tests/test_sd_access.py tests/test_sd_sla_core_changes.py
tests/test_tasks_deploy.py tests/test_instructions_deploy.py
tests/test_messenger_deploy.py tests/test_lists_access.py
tests/test_tasks_core_changes.py tests/test_deploy_files.py
tests/test_extensions.py tests/test_org_permissions.py
```

Результат 2026-12-07: **176 прошли, 0 упали** за 3:44. Новый файл
`backend/tests/test_collabs_deploy.py` — **7 прошли, 0 упали**; вместе с ним
совместный целевой прогон 14 файлов — **183 прошли, 0 упали** за 3:48. Новый
файл проверяет право 37, меню 36, строку модуля, хвост `INSTALLED_APPS`,
nginx 105m и неизменные числа 46/34/66/11.

Прежние точные проверки обновлены без ослабления — только числа, наборы и
имена: права 37, меню 36, `apps.collabs` после `apps.documents`, location
загрузки диска коллабы. Cron, `POINTS`, каталог уведомлений и назначения
`StoredFile` остались прежними.

## E2E

Файл `backend/tests/e2e/test_t33_collabs.py`, четыре сценария:

1. сотрудник с `collabs.use` создаёт коллабу и видит чат, задачи, диск и
   участников; список показывает название и описание;
2. приглашение гостя: письмо `collab.invitation` в Mailpit, ссылка с кодом во
   фрагменте, пароль и вход без TOTP; гость видит только свою коллабу,
   `/staff/`, `/search/`, `/feed/` и чужая коллаба — 404;
3. гость пишет в чат, создаёт задачу и загружает файл; сотрудник видит их;
   исключение гостя прекращает доступ, история остаётся; мягкое удаление
   коллабы закрывает страницу;
4. 360 px: список, страница коллабы и вход гостя без горизонтальной прокрутки.

Команда: `crm-work/slice033/browser/run-t33.sh <browser>`.

**Результат 2026-12-07: 4/4 в каждом браузере** — chromium, firefox, edge,
yandex. Перед прогоном стенд обновлён; E2E дополнительно поймал два дефекта:
файл показывался «проверяется» без перезагрузки и верхняя панель давала
горизонтальную прокрутку на 360 px — оба исправлены (перезагрузка в тесте и
общий CSS-фикс панели).

## Полный прогон backend

**Результат 2026-12-08: 6266 passed, 0 failed, 3 deselected**, 1:23:57
(`full.status=passed`, `full.exit=0`, `crm-work/slice033/full.log`).
Первый прогон 2026-12-07/08 дал 7 падений: метка журнала `form`, native
`type=date` в шаблоне коллабы, ожидание кода отказа гостю и четыре
зависевших от даты/перехода через полночь проверки. Все исправлены;
повторный прогон — чистый.

## Стенд

**Стенд обновлён 2026-12-07:** миграции `core 0025`, `collabs 0001`,
`tasks 0011`, `disk 0003` применены; образ `crm-portal:local` пересобран,
службы `migrate`, `web`, `web-heavy`, `worker*`, `scheduler`, `standtools` и
`nginx` пересозданы. Сброс стенда не выполнялся.

## Ограничения и backlog

- Вне среза: превращение рабочей группы в коллабу, гости в обычных группах,
  приглашение гостем, самостоятельная регистрация; звонки, встречи,
  календарь и квоты; публичные ссылки диска для гостей и справочник гостей.
- **2FA гостей не запрашивается** — осознанное исключение владельца
  (ADR-0033 п. 5); компенсация — одноразовая ссылка на 7 дней, пароль по
  политике, блокировки и короткая сессия. 2FA сотрудников не менялась.
- Запись гостя при удалении не стирается физически: `PROTECT`-ссылки сообщений
  и задач требуют строку; выполняется обезличивание. Это отличие от буквального
  «удалить запись» ADR-0033 п. 15 зафиксировано в отчёте среза.
- Новых видов уведомлений нет: каталог 66; гостю уведомления не адресуются,
  непрочитанное он видит на странице коллабы.
- `specs/028-communication/**` не изменялся; секреты, коды приглашений и
  пароли в отчётах — только `***`.