---
id: PLAN-021
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-021, CONST
основан_на: SPEC-021 sha256:c45b15e74623d220cee53d4f39342e129375614116f146e33f15878185151937
подпись: Максим | 2026-12-01T17:49+03:00 | sha256:ae76df96ab9f3a92b83cc39adaaef7bd6860086355557ca06cbdeef676cbb154
---

# План среза 021: рабочие группы и проекты

**Цель:** реализовать CAP-49 по SPEC-021: группы и проекты, участники и роли,
приглашения и заявки, архив, права и связь задач с группой.

**Архитектура:** новое приложение `apps.groups` хранит команды, участников,
приглашения и заявки. Задача получает необязательную ссылку на группу;
видимость задач расширяется членством в группе, остальные правила SPEC-009
не меняются. Все мутации состава идут через блокировку строки группы и
уникальные ограничения.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright.
Новых внешних зависимостей нет.

## Общий протокол

- Вход — `groups.use` для списка, карточки и вступления; создание —
  `groups.create`. Оба права выданы «Сотруднику ИТ» и «Администратору
  портала»; особых прав администратора внутри чужих групп нет.
- Все действия — POST с CSRF; карточка и список — GET. Уволенные и
  заблокированные не приглашаются и не вступают; уволенный участник
  не видит группу.
- Записи журнала и уведомления — в транзакции действия; текст заявки
  не попадает в журнал, уведомления, ленту и диагностику.
- Этапы последовательны: RED → реализация → GREEN → независимое ревью →
  коммит. Прогоны БД — под общей блокировкой; долгие — через
  `systemd-run --user` со статусом, логом и кодом выхода.

## 1. Хранение, права и задачи — FR-979…981, FR-986…988, NFR-771

- Новое приложение `apps.groups` (`backend/apps/groups/`), регистрация в
  `backend/config/settings.py:43` после `apps.tasks`; адреса — в
  `backend/config/urls.py` после задач.
- `Group`: вид `group|project`, название 1–200, описание ≤5000,
  конфиденциальность `open|closed`, срок проекта (null), владелец (PROTECT),
  `created_at`, `updated_at`, `archived_at`, `deleted_at`. Проверки: срок
  только у проекта, виды и конфиденциальность из белого списка; уникальность
  названия среди неудалённых без учёта регистра (функциональный индекс
  `lower(title)`, имя ≤30: `groups_group_title_uniq`).
- `GroupMember`: группа, сотрудник, роль `owner|moderator|member`,
  `created_at`; уникальность `(group, user)`; владелец один — частичный
  уникальный индекс по группе с ролью `owner` (`groups_group_owner_uniq`).
- `GroupInvite`: группа, получатель, автор, `created_at`; уникальность
  `(group, user)`.
- `GroupRequest`: группа, заявитель, текст ≤500, `created_at`; уникальность
  `(group, user)`.
- `Task.group` — `ForeignKey("groups.Group", null=True, SET_NULL,
  related_name="tasks")`; миграция `tasks 0007_task_group` после `0006` и
  `groups 0001`. Индекс `(group, status)` — `tasks_task_group_status`.
- Миграция `core 0020_groups_permissions`: `groups.use` («Работа
  с группами») и `groups.create` («Создание групп и проектов»), выдача
  встроенным ролям «Сотрудник ИТ» и «Администратор портала»; повторный
  запуск идемпотентен.
- Очистка: только `apps.groups.stand` (полный сброс стенда), без
  автоматического `purge`: группы, участники, приглашения и заявки удаляются
  в `apps.groups.stand`; ссылка задачи обнуляется `SET_NULL`.
  `apps.groups.extensions` регистрируется **после** задач, поэтому обратный
  вызов сброса стирает группы **первыми**, затем задачи; тест закрепляет
  этот порядок. Автоматическая уборка групп по сроку в срез не входит.
- RED → GREEN: `tests/test_groups_models.py` —
  `test_kind_privacy_and_project_deadline_checks`,
  `test_title_unique_case_insensitive_among_active`,
  `test_one_owner_and_unique_membership`,
  `test_invite_and_request_unique_pair`,
  `test_task_group_fk_set_null_and_index`,
  `test_permissions_seeded_and_idempotent`,
  `test_stand_reset_order_groups_before_tasks`.
- Ворота: модели групп, задачи, миграции; `makemigrations groups tasks core
  --check --dry-run`; тесты сброса и хранения.

## 2. Жизненный цикл группы и состав — FR-979…987, FR-991…995, NFR-771

- `backend/apps/groups/services/access.py`: `member_role`, `is_member`,
  `can_view`, `can_edit`, `can_manage_members`, `can_delete`, `visible_groups`;
  закрытая группа — только участник; незнакомец видит краткую карточку по
  прямой ссылке, если группа не архивная и не удалённая.
- `services/groups.py`: `create`, `update`, `set_privacy`, `archive`,
  `restore`, `delete`, `transfer_owner`; блокировка строки группы; запрет
  удаления неархивной и архивной с задачами, включая мягко удалённые;
  передача владения атомарна.
- `services/members.py`: `join`, `leave`, `invite`, `cancel_invite`,
  `request_join`, `cancel_request`, `approve_request`, `reject_request`,
  `remove_member`, `set_moderator`, `unset_moderator`; проверки роли, статуса
  сотрудника и дублей; журнал и уведомления.
- **Единый порядок блокировок:** `tasks:time:access` (только если операция
  отзывает доступ к задачам/таймерам — **исключительный** режим до любых
  строк) → `groups:access` (**исключительный** для изменений состава,
  архива, удаления, передачи владения, смены `Task.group`; shared не
  повышается до exclusive внутри транзакции) → строка группы → задачи
  группы по возрастанию pk → слоты таймеров по возрастанию pk. Изменение
  задачи с группой берёт `groups:access` и группу до задачи. Исключение
  участника, выход и потеря `groups.use` вызывают
  `time_entries.record_revocation`/`close_lost_access` для задач группы;
  после блокировок состояние группы, членство и право перечитываются,
  устаревшее действие получает отказ без изменений. Две конкурентные
  отзывающиеся операции сериализуются exclusive-ключом, без взаимной
  блокировки.
- Аудит: `groups.created`, `groups.changed`, `groups.privacy_changed`,
  `groups.archived`, `groups.restored`, `groups.deleted`,
  `groups.member_added`, `groups.member_removed`, `groups.role_changed`,
  `groups.invited`, `groups.requested`, `groups.request_decided`,
  `groups.owner_transferred`; без текста заявки.
- Уведомления: `apps/groups/notify_kinds.py` — `groups.invited` (270),
  `groups.requested` (271), `groups.decided` (272), `groups.removed` (273),
  модуль «Группы», `default_channels=("portal",)`, `channels=("portal",)`,
  доступность по `groups.use`; регистрация в `extensions.register_all`.
  Точно обновить существующие каталожные списки и тесты:
  `tests/test_notify_catalog.py` (TABLE, модули и количества),
  `tests/test_notify_catalog_2.py` (строки страницы, TITLES, размер каталога),
  `tests/test_notify_prefs.py` (список, TITLES, модуль),
  `tests/test_messenger_notify_2.py` (MODULE_COUNTS и размер 52 → 56);
  отдельно проверить, что внешние каналы для новых строк недоступны.
- RED → GREEN: `tests/test_groups_service.py` —
  `test_create_owner_and_duplicate_title`,
  `test_open_join_and_closed_direct_card`,
  `test_invite_accept_decline_and_duplicate`,
  `test_request_approve_reject_and_duplicate`,
  `test_moderator_rights_and_owner_protection`,
  `test_transfer_owner_changes_roles`,
  `test_leave_owner_requires_transfer`,
  `test_archive_and_restore_read_only`,
  `test_delete_only_archived_empty_group`,
  `test_audit_no_request_text_and_notifications`;
  конкурентные — `tests/test_groups_races.py` (только состав и владение):
  `test_two_owner_transfers_one_owner`,
  `test_join_and_approve_one_member`,
  `test_two_revocations_serialize` — оба порядка, одно событие.
- Ворота: сервисные тесты групп, права, уведомления, журнал; регрессии
  задач и оргструктуры.

## 3. Задачи группы — FR-988…990, NFR-768, NFR-770

- `apps/tasks/services/access.py:45`: `visible` добавляет
  `task.group_id` и членство смотрящего в группе (архивная группа сохраняет
  видимость участникам, удалённая — нет). Администратор и руководитель
  правил не получают.
- `apps/tasks/services/list.py:23`: условие видимости добавляет задачи групп
  смотрящего; фильтр `group` из белого списка; пресет «Мои группы».
- Создание и правка задачи: `services/tasks.py` принимает `group`, проверяет
  право `access.can_edit_fields` **и** членство в целевой группе; снятие
  группы требует только права правки. `views/pages.py`/`views/actions.py`
  передают поле; карточка и форма показывают группу.
- **Read-only архивной группы:** общий guard `tasks.services.access` или
  `tasks.services.groups`, применяемый в одном месте к мутациям задачи:
  статус, удаление, правка полей, комментарии (добавление/правка/удаление),
  чек-листы, файлы, старт/ручная запись/правка/удаление времени. Исключение —
  остановка уже идущего таймера (чтобы не оставить активную запись).
  Guard применяется и в сервисах, и в HTTP-адресах `backend/apps/tasks/urls.py:20–40`.
- **Права раздельно:** групповая видимость задачи учитывается только при
  наличии `tasks.use`; карточка группы без `tasks.use` не показывает задачи,
  счётчики и ссылки. Отзыв `groups.use` или членства убирает групповую
  видимость, но не доступ по автору/исполнителю/участнику/руководителю.
- `groups.services.tasks`: доступные задачи группы для карточки (один
  запрос с видимостью), счётчики.
- RED → GREEN: `tests/test_groups_tasks.py` —
  `test_member_sees_group_task_nonmember_not`,
  `test_open_group_does_not_widen_task_visibility`,
  `test_group_filter_in_task_list`,
  `test_archived_group_tasks_read_only` (все входы P-1 и исключение
  остановки таймера),
  `test_assignee_outside_group_still_sees_task`,
  `test_removed_member_loses_group_task_but_keeps_assignee_visibility`,
  `test_group_task_query_count_constant`,
  `test_member_without_edit_cannot_change_group_link`,
  `test_editor_without_membership_cannot_choose_group`,
  `test_groups_use_and_tasks_use_are_separate`;
  интеграционные гонки — `tests/test_groups_races.py`:
  `test_archive_and_task_create_one_outcome`,
  `test_delete_and_task_group_one_outcome`,
  `test_remove_member_and_timer_start_one_outcome` — оба порядка,
  одно событие и закрытый таймер потерявшего доступ.
- Ворота: тесты задач, групп, списка, карточки, прав; полный набор задач.

## 4. Интерфейс — FR-979…997, NFR-772

- Адреса: `/groups/`, `/groups/<id>/`, `/groups/new/`,
  `/groups/<id>/edit/`, действия состава и задач; меню «Группы» (order 4,
  `groups.use`); отдельных ссылок из карточки сотрудника нет — вне среза.
- Шаблоны `backend/templates/groups/{list,card,form,members,requests}.html`:
  список «Мои / Открытые / Архив», поиск, карточка с видом,
  конфиденциальностью, владельцем, сроком проекта, участниками, ролями,
  задачами и действиями по роли; краткая карточка закрытой группы с заявкой.
- Формы: создание/правка, приглашение, заявка с текстом, одобрение/отказ,
  назначение модератора, исключение, передача владения, архив, удаление.
- Задачи: поле «Группа» в форме задачи, фильтр в списке, ссылка в карточке
  задачи; стили `backend/static/groups/groups.css`, подключение в
  `backend/templates/_assets.html`.
- RED → GREEN: `tests/test_groups_views.py` —
  `test_list_tabs_and_closed_group_hidden`,
  `test_card_actions_by_role`,
  `test_closed_direct_card_minimal`,
  `test_invited_row_visible_to_invitee_only`,
  `test_create_edit_and_archive_forms`,
  `test_invite_request_decide_forms`,
  `test_task_group_field_and_filter`,
  `test_group_card_tasks_require_tasks_use`,
  `test_task_group_link_requires_edit_and_membership`,
  `test_360_and_date_widget`,
  `test_post_csrf_and_refusals_change_nothing`.
- Ворота: представления групп, задач, список, карточка, `test_date_field`,
  базовые страницы.

## 5. Браузер, нагрузка и приёмка — FR-979…997, NFR-769…773

- Playwright `backend/tests/e2e/test_t21_groups.py` (соответствие
  приёмке 1–8):
  `test_create_open_and_closed_group` (1),
  `test_closed_card_minimal_and_request_approved` (2),
  `test_roles_moderator_invite_remove_and_owner_transfer` (3),
  `test_invitation_decisions_and_notifications` (4),
  `test_group_task_visible_to_members_and_filter` (5),
  `test_archive_read_only_restore_and_delete_rules` (6),
  `test_audit_has_no_request_text_and_hidden_data` (7),
  `test_360_list_and_card` (8).
- Замер списка групп: 100 групп и 500 участников, один запрос; протокол
  в `specs/021-groups/acceptance.md`.
- Полный серверный прогон, браузеры Chromium/Firefox/Edge/Яндекс,
  отчёт приёмки с таблицей `FR → T → тест → пункт`.
- Ворота: целевые модули, полный прогон, Playwright, `tools/sdd.py проверить`,
  `python3 -m unittest discover -s tools -p "test_*.py"`; ревью и коммит.
