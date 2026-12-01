---
id: TASKS-021
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-021
основан_на: PLAN-021 sha256:ae76df96ab9f3a92b83cc39adaaef7bd6860086355557ca06cbdeef676cbb154
подпись: Максим | 2026-12-01T17:49+03:00 | sha256:e66752ae79ac17afdfb528e576c6f84b5f990f364912e9da497905e334c2c514
---

# Задачи среза 021: рабочие группы и проекты

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общей блокировкой `../crm-work/slice005/stage2/test.lock`;
долгие — через `systemd-run --user` со статусом, логом и кодом выхода.
Сброс стенда — только по решению владельца. Данные синтетические, секреты `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <файлы относительно backend/> -q`.
RED фиксируется как падение именно ожидаемого поведения (нет приложения,
нет поля, неверный исход), а не синтаксическая ошибка.

## Этап 1. Хранение, права и связи

- [ ] T-21001 [code] Новое приложение `apps.groups`: `Group` (вид `group|project`, название 1–200, описание ≤5000, `open|closed`, срок проекта, владелец PROTECT, `created_at`, `updated_at`, `archived_at`, `deleted_at`), `GroupMember` (роль `owner|moderator|member`), `GroupInvite`, `GroupRequest` (текст ≤500); уникальность названия без регистра среди неудалённых, одна строка участника, один владелец, одна пара приглашения/заявки; миграция `groups 0001`. `tests/test_groups_models.py`: `test_kind_privacy_and_project_deadline_checks`, `test_title_unique_case_insensitive_among_active`, `test_one_owner_and_unique_membership`, `test_invite_and_request_unique_pair` — (FR-979 / FR-980 / FR-984 / FR-985 / NFR-771).
- [ ] T-21002 [code] `Task.group` (`ForeignKey("groups.Group", null=True, SET_NULL, related_name="tasks")`), миграция `tasks 0007_task_group` после `0006`, индекс `(group, status)`; `core 0020_groups_permissions` с `groups.use` и `groups.create` для «Сотрудника ИТ» и «Администратора портала»; регистрация приложения и адресов. `tests/test_groups_models.py`: `test_task_group_fk_set_null_and_index`, `test_permissions_seeded_and_idempotent` — (FR-988 / FR-991).
- [ ] T-21003 [code] Только `apps/groups/stand.py`: группы, участники, приглашения, заявки — зависимые раньше; ссылка задачи `SET_NULL`; без автоматического `purge`. `apps/groups/extensions` регистрируется после задач, поэтому обратный сброс стирает группы первыми, затем задачи; тест закрепляет порядок. `tests/test_groups_models.py`: `test_stand_reset_order_groups_before_tasks` — (FR-987 / NFR-771).
- [ ] T-21004 [arch] Ворота: `tests/test_groups_models.py tests/test_tasks_models.py tests/test_tasks_stand.py tests/test_tasks_retention.py`; `makemigrations groups tasks core --check --dry-run`; ревью и коммит — (FR-979…991 / NFR-771).

## Этап 2. Жизненный цикл и состав

- [ ] T-21005 [code] `services/access.py`: `member_role`, `is_member`, `can_view`, `can_edit`, `can_manage_members`, `can_delete`, `visible_groups`; закрытая группа видна участникам, краткая карточка — незнакомцу по прямой ссылке, архив — участникам. `tests/test_groups_service.py`: `test_open_join_and_closed_direct_card`, `test_closed_group_hidden_from_list_and_search` — (FR-981 / NFR-768).
- [ ] T-21006 [code] `services/groups.py`: `create`, `update`, `set_privacy`, `archive`, `restore`, `delete`, `transfer_owner`; единый порядок блокировок `tasks:time:access` → группа → задачи по pk → слоты; запрет удаления неархивной и архивной с задачами, включая мягко удалённые; смена владельца атомарна; журнал `groups.*`. `tests/test_groups_service.py`: `test_create_owner_and_duplicate_title`, `test_transfer_owner_changes_roles`, `test_archive_and_restore_read_only`, `test_delete_only_archived_empty_group`, `test_audit_shape`; `tests/test_groups_races.py`: `test_two_owner_transfers_one_owner`, `test_two_revocations_serialize` — (FR-979 / FR-980 / FR-983 / FR-986 / FR-987 / FR-993 / NFR-771).
- [ ] T-21007 [code] `services/members.py`: `join`, `leave`, `invite`, `cancel_invite`, `request_join`, `cancel_request`, `approve_request`, `reject_request`, `remove_member`, `set_moderator`, `unset_moderator`; проверки роли, статуса, дублей; владелец не выходит без передачи; модератор не трогает владельца и модераторов; при выходе/исключении — `time_entries.record_revocation`/`close_lost_access` для задач группы; журнал и уведомления. `tests/test_groups_service.py`: `test_invite_accept_decline_and_duplicate`, `test_request_approve_reject_and_duplicate`, `test_moderator_rights_and_owner_protection`, `test_leave_owner_requires_transfer`, `test_audit_no_request_text_and_notifications`; `tests/test_groups_races.py`: `test_join_and_approve_one_member` — (FR-982…985 / FR-992 / FR-996 / NFR-771).
- [ ] T-21008 [code] `apps/groups/notify_kinds.py`: `groups.invited` (270), `groups.requested` (271), `groups.decided` (272), `groups.removed` (273), модуль «Группы», `default_channels=("portal",)`, `channels=("portal",)`, доступность `groups.use`. Обновить `tests/test_notify_catalog.py` (TABLE, модули/количества), `tests/test_notify_catalog_2.py` (строки, TITLES, размер), `tests/test_notify_prefs.py` (список, TITLES, модуль), `tests/test_messenger_notify_2.py` (MODULE_COUNTS, 52 → 56); селекторы: `test_catalog_kind_codes_titles_and_modules_match_plan_table`, `test_catalog_default_channels_per_kind`, `test_my_notifications_page_rows_show_kind_title_and_module`, `test_table_rows_show_kind_title_and_module`, `test_catalog_has_40_kinds_and_two_messenger_rows`; `test_groups_service.py::test_audit_no_request_text_and_notifications` — (FR-992).
- [ ] T-21009 [arch] Ворота: `tests/test_groups_service.py tests/test_groups_races.py tests/test_notify_catalog.py tests/test_notify_catalog_2.py tests/test_notify_prefs.py tests/test_messenger_notify_2.py tests/test_permissions.py tests/test_org_structure.py`; ревью и коммит — (FR-979…987 / FR-991…996).

## Этап 3. Задачи группы

- [ ] T-21010 [code] Видимость: `tasks/services/access.py` добавляет членство в группе (только при `tasks.use`); `tasks/services/list.py` — условие и фильтр `group`; `services/tasks.py` принимает `group` при создании/правке: требуется `can_edit_fields` и членство в целевой группе, снятие — только право правки; read-only guard архивной группы применяется к статусу, удалению, полям, комментариям, чек-листам, файлам, старту/ручной записи/правке/удалению времени (исключение — остановка идущего таймера) в сервисах и `tasks/urls.py:20–40`; карточка и форма показывают группу; карточка группы — доступные задачи. `tests/test_groups_tasks.py`: `test_member_sees_group_task_nonmember_not`, `test_open_group_does_not_widen_task_visibility`, `test_group_filter_in_task_list`, `test_archived_group_tasks_read_only`, `test_assignee_outside_group_still_sees_task`, `test_removed_member_loses_group_task_but_keeps_assignee_visibility`, `test_group_task_query_count_constant`, `test_member_without_edit_cannot_change_group_link`, `test_editor_without_membership_cannot_choose_group`, `test_groups_use_and_tasks_use_are_separate`; интеграционные гонки — `tests/test_groups_races.py`: `test_archive_and_task_create_one_outcome`, `test_delete_and_task_group_one_outcome`, `test_remove_member_and_timer_start_one_outcome` — (FR-988…990 / FR-997 / NFR-768 / NFR-770 / NFR-771).
- [ ] T-21011 [arch] Ворота: `tests/test_groups_tasks.py tests/test_groups_races.py tests/test_tasks_list.py tests/test_tasks_access.py tests/test_tasks_edit.py tests/test_tasks_card_section.py`; ревью и коммит — (FR-988…990 / FR-997 / NFR-768 / NFR-770 / NFR-771).

## Этап 4. Интерфейс

- [ ] T-21012 [code] Адреса `/groups/`, `/groups/<id>/`, `/groups/new/`, `/groups/<id>/edit/` и действия состава; меню «Группы» (order 4, `groups.use`); шаблоны списка, карточки, формы, участников и заявок; краткая карточка закрытой группы; действия по роли; формы POST с CSRF. `tests/test_groups_views.py`: `test_list_tabs_and_closed_group_hidden`, `test_card_actions_by_role`, `test_closed_direct_card_minimal`, `test_invited_row_visible_to_invitee_only`, `test_group_card_tasks_require_tasks_use`, `test_task_group_link_requires_edit_and_membership`, `test_create_edit_and_archive_forms`, `test_invite_request_decide_forms`, `test_post_csrf_and_refusals_change_nothing` — (FR-979…997 / NFR-768).
- [ ] T-21013 [code] Задачи в интерфейсе: поле «Группа» в форме задачи, фильтр в списке, ссылка в карточке; стили `backend/static/groups/groups.css` и подключение в `_assets.html`; 360 px и портальный виджет даты. `tests/test_groups_views.py`: `test_task_group_field_and_filter`, `test_360_and_date_widget` — (FR-990 / FR-995 / NFR-772).
- [ ] T-21014 [arch] Ворота: `tests/test_groups_views.py tests/test_tasks_list.py tests/test_date_field.py tests/test_tasks_card_section.py`; ревью и коммит — (FR-979…996 / NFR-772).

## Этап 5. Браузер, нагрузка и приёмка

- [ ] T-21015 [code] Playwright `backend/tests/e2e/test_t21_groups.py`: `test_create_open_and_closed_group` (1), `test_closed_card_minimal_and_request_approved` (2), `test_roles_moderator_invite_remove_and_owner_transfer` (3), `test_invitation_decisions_and_notifications` (4), `test_group_task_visible_to_members_and_filter` (5), `test_archive_read_only_restore_and_delete_rules` (6), `test_audit_has_no_request_text_and_hidden_data` (7), `test_360_list_and_card` (8) — (FR-979…997 / NFR-772).
- [ ] T-21016 [arch] Замер списка: 100 групп и 500 участников, один запрос; протокол в `specs/021-groups/acceptance.md`; полный серверный прогон, четыре браузера, отчёт приёмки `FR → T → тест → пункт`, SDD и тесты инструментов; ревью и коммит — (NFR-769 / NFR-771 / NFR-773).
