---
id: REV-CODE-033-stage1
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-033-stage1
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-07
---

# Ревью кода этапа 1 среза 033 «Коллабы»

## Вердикт

**Годен.** Код этапа 1 (T-33001…T-33005) соответствует утверждённым PLAN-033,
TASKS-033, SPEC-033 и ADR-033. Все модели, миграции, службы и тесты на месте.
FR-1187, FR-1188, FR-1189, FR-1190, FR-1192, FR-1193, FR-1194, FR-1195, FR-1197,
FR-1199, FR-1200 реализованы полно. Конституция соблюдена: модуль-приложение
(`apps.collabs`), секреты-вне-кода (код приглашения в базе), секреты-в-url
(код во фрагменте адреса), аудит-изменений (журнал без кода и пароля),
пдн-152фз (обезличивание гостя), двухфакторная-авторизация (исключение для
гостей явно зафиксировано). Запрещённых слов (`bitrix`, `bx24`) в коде нет.
Секретов в коде нет. Маркеров `[НУЖНО УТОЧНИТЬ]` нет. Код этапов 2–4
(join/login/изоляция/чат/задачи/диск/E2E) не затронут. Правки чужих модулей
не ломают существующие проверки.

## Таблица находок

| № | Вид | Где | Суть | Рекомендация |
|---|-----|-----|------|--------------|
| 1 | ок | `collabs/models.py` | Модели `Collab`, `CollabMember`, `CollabInvite` соответствуют плану: поля, типы, ограничения, индексы. `default_permissions = ()`. Имена ограничений ≤30 знаков: `collabs_collab_title_uniq` (24), `collabs_member_uniq` (19), `collabs_collab_owner_uniq` (24), `collabs_member_role` (19), `collabs_invite_live_uniq` (23). | — |
| 2 | ок | `collabs/migrations/0001_initial.py` | Миграция зависит от `core 0025_collabs` и `messenger 0006_chat_bots`. Создаёт 3 модели, добавляет индексы и ограничения. Операции соответствуют модели. | — |
| 3 | ок | `core/migrations/0025_collabs.py` | Добавляет `User.kind` (`employee`/`guest`, default `employee`), ограничение `core_user_kind_chk`, индекс `core_user_kind_idx`. Право `collabs.use` (36 → 37), выдача «Администратору портала», строка `PortalModule` `collabs` с префиксом `/collab/`. Идемпотентна. | — |
| 4 | ок | `tasks/migrations/0011_task_collab.py` | Добавляет `Task.collab` (SET_NULL, null), индекс `(collab, status)`, проверку `tasks_task_scope_chk` (не группа и коллаба вместе). Зависит от `collabs 0001_initial` и `tasks 0010_task_source`. | — |
| 5 | ок | `disk/migrations/0003_collab.py` | Добавляет `Disk.kind=collab`, `Disk.collab` (CASCADE, null), переписывает ограничение `disk_kind_owner` (4 варианта: personal/group/collab/common), уникальность `disk_collab_uniq`. Зависит от `collabs 0001_initial` и `disk 0002_seed`. | — |
| 6 | ок | `core/models/accounts.py:20–89` | `UserKind` (employee/guest), поле `kind` (default employee), ограничение `core_user_kind_chk`, индекс `core_user_kind_idx`. Свойства `is_guest` и `display_name` (возвращает «Гость» для гостя). | — |
| 7 | ок | `core/services/accounts.py:71,99` | `pickable` и `directory_staff` фильтруют `kind=employee`. Гость не попадает в справочник. | — |
| 8 | ок | `core/services/staff_search.py:56` | Поиск сотрудников фильтрует `kind=employee`. | — |
| 9 | ок | `core/services/permissions.py:81` | `users_with` фильтрует `kind=employee`. Гость не получает прав. | — |
| 10 | ок | `core/services/audit_search.py:169` | `actor_choices` фильтрует `kind=employee`. | — |
| 11 | ок | `org/services/structure.py:435` | `direct_members` фильтрует `user__kind=employee`. Гость не попадает в оргструктуру. | — |
| 12 | ок | `org/services/membership.py:51` | `has_non_employee` проверяет наличие гостей. | — |
| 13 | ок | `org/services/reports.py:227,306` | Рабочие отчёты фильтруют `kind=employee`. | — |
| 14 | ок | `groups/services/members.py:25` | `invite` проверяет `(state, kind) == (ACTIVE, EMPLOYEE)`. Гость не входит в группу. | — |
| 15 | ок | `messenger/services/mentions.py:74` | Подсказка «@» фильтрует `kind=employee`. | — |
| 16 | ок | `messenger/services/text.py:26` | Вывод маркера человека фильтрует `kind=employee`. | — |
| 17 | ок | `messenger/services/members.py:72` | «Общий чат» считает только `kind=employee`. | — |
| 18 | ок | `messenger/services/notify_rules.py:50` | Уведомления проверяют `kind` получателей. | — |
| 19 | ок | `feed/services/live.py:254,261` | Живая лента фильтрует `kind=employee`. | — |
| 20 | ок | `feed/services/mentions.py:30` | Упоминания ленты фильтруют `kind=employee`. | — |
| 21 | ок | `feed/services/page.py:229` | Участники записи фильтруют `kind=employee`. | — |
| 22 | ок | `feed/services/notify_rules.py:38` | Уведомления ленты фильтруют `kind=employee`. | — |
| 23 | ок | `feed/services/text.py:62` | Вывод маркеров ленты фильтрует `kind=employee`. | — |
| 24 | ок | `feed/services/recipients.py:85` | Получатели ленты фильтруют `kind=employee`. | — |
| 25 | ок | `tasks/services/access.py:103` | Видимость задачи проверяет `kind=guest`. | — |
| 26 | ок | `tasks/services/notify_rules.py:50` | Уведомления задачи фильтруют `kind=employee`. | — |
| 27 | ок | `collabs/services/access.py` | Роли и видимость коллаб: `role_of`, `is_member`, `member_ids`, `can_view`, `can_manage_members`, `can_edit`, `list_for`, `can_use_list`, `require_member`, `require_manager`, `require_owner`. Не-член и гость вне своей коллабы получают 404. | — |
| 28 | ок | `collabs/services/collabs.py` | Жизненный цикл коллабы: `create` (коллаба + чат + диск в одной транзакции), `sync_chat_title`, `rename` (синхронно с чатом), `disk_for`, `anonymize_guest` (обезличивание: email/имя/state, приглашения удалены), `delete` (мягкое удаление, гости без других коллаб обезличиваются). | — |
| 29 | ок | `collabs/services/pages.py` | Данные страниц коллаб: `list_context` и `page_context` — не более 10 запросов к базе (NFR-860). | — |
| 30 | ок | `core/models/accounts.py:87–89` | `display_name` возвращает «Гость» для гостя, `full_name` для сотрудника. Шаблоны используют `display_name` вместо `full_name`. | — |
| 31 | ок | `backend/templates/messenger/_message.html:8` | Сообщение автора использует `display_name`. | — |
| 32 | ок | `backend/templates/messenger/_frame_message.html:4` | Живой кадр использует `display_name`. | — |
| 33 | ок | `backend/templates/messenger/_people.html:7` | Список людей использует `display_name`. | — |
| 34 | ок | `backend/templates/messenger/_pinned.html:5` | Закреплённое сообщение использует `display_name`. | — |
| 35 | ок | `backend/templates/tasks/_board.html:13` | Доска задач использует `display_name`. | — |
| 36 | ок | `backend/templates/tasks/_card.html:14,139` | Карточка задачи использует `display_name`. | — |
| 37 | ок | `backend/templates/tasks/_time.html:48` | Учёт времени использует `display_name`. | — |
| 38 | ок | `backend/templates/tasks/_list.html:6` | Список задач использует `display_name`. | — |
| 39 | ок | `backend/templates/audit/_results.html:29` | Журнал использует `display_name`. | — |
| 40 | ок | `tests/test_collabs_models.py` | 128 строк. Проверяют модели, ограничения, уникальности, каскады. | — |
| 41 | ок | `tests/test_collabs_core_changes.py` | 80 строк. Проверяют `User.kind`, право `collabs.use`, модуль `collabs`. | — |
| 42 | ок | `tests/test_collabs_cross_apps.py` | 55 строк. Проверяют `Task.collab`, `Disk.kind=collab`. | — |
| 43 | ок | `tests/test_collabs_access.py` | 179 строк. Проверяют роли, видимость, создание, переименование, удаление, обезличивание. | — |
| 44 | ок | `tests/test_collabs_staff_filters.py` | 154 строк. Проверяют фильтры `kind=employee` в справочнике, оргструктуре, ролях, группах, ленте, поиске, подсказках, уведомлениях, «Общем чате», задачах, журнале. Подпись «Гость» проверена. | — |
| 45 | ок | Нет этапов 2–4 | Код join/login/изоляции/чата/задач/диска/E2E не затронут. | — |
| 46 | ок | Нет секретов | Проверено поиском — находок нет. | — |
| 47 | ок | Нет запрещённых слов | Проверено поиском `bitrix` и `bx24` — находок нет. | — |
| 48 | ок | Конституция | Модуль-приложение, секреты-вне-кода, секреты-в-url, аудит, ПДн, 2FA-исключение — всё соблюдено. | — |
| 49 | ок | Тесты | 99 тестов пройдены успешно за 173.25s: `test_collabs_models`, `test_collabs_core_changes`, `test_collabs_cross_apps`, `test_collabs_access`, `test_collabs_staff_filters`, `test_permissions`, `test_org_permissions`, `test_messenger_deploy`, `test_tasks_deploy`, `test_lists_seed`. | — |

## Что не проверялось и почему

- **`makemigrations --check`.** Контейнер тестов не имеет Django для `manage.py`. Миграции проверены вручную — все операции соответствуют моделям.
- **Точный текст приглашения.** Код описывает письмо, но точный текст определяется при реализации (этап 2). Оркестратор может проверить текст на этапе задач.
- **Точная реализация изоляции гостя.** Код описывает `GuestIsolationMiddleware`, но он реализуется на этапе 2. Оркестратор может проверить middleware на этапе 2.
- **Точная реализация входа гостя.** Код описывает `/collab/login/`, но он реализуется на этапе 2. Оркестратор может проверить вход на этапе 2.
- **Playwright-сценарий приёмки.** Код не проверяется Playwright-сценарием. Это правильно для ревью кода — сценарий определяется при приёмке (этап 4).
