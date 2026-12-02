---
id: TASKS-022
вид: задачи
статус: утверждён
версия: 2
зависит_от: PLAN-022
основан_на: PLAN-022 sha256:22e6a4f3acae014848421153f43bb8bbba991effcb6748926290ba2a6c7d26a9
подпись: Максим | 2026-12-02T08:15+03:00 | sha256:47ae870514078d664306b6602e4be4081eb756689424c51fc896c44c22a54fc4
---

# Задачи среза 022: потоки и распределение задач

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общей блокировкой `../crm-work/slice005/stage2/test.lock`;
долгие — через `systemd-run --user` со статусом, логом и кодом выхода.
Сброс стенда — только по решению владельца. Данные синтетические, секреты `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <файлы относительно backend/> -q`.
RED фиксируется как падение именно ожидаемого поведения (нет модели, нет
поля, неверный исход), а не синтаксическая ошибка.

## Этап 1. Модель, миграции и сброс

- [ ] T-22001 [code] `apps/groups/models.py`: `TaskFlow` (`group` OneToOne
  CASCADE `related_name="flow"`, `mode` `queue|manual`, `enabled` default
  False, `workdays` 1–365, `manual_distributor` PROTECT null,
  `last_assignee` SET_NULL null, `updated_by` SET_NULL null, `created_at`,
  `updated_at`); ограничения: один поток на группу, диапазон рабочих дней,
  включённый ручной режим требует распределителя; миграция
  `groups 0002_task_flow` после `groups 0001`, зависимость от пользователя.
  `tests/test_task_flow_models.py::test_one_flow_per_group`,
  `::test_workdays_range_and_manual_requires_distributor`,
  `::test_flow_model_defaults` — (FR-998 / FR-999 / NFR-771).
- [ ] T-22002 [code] `apps/tasks/models.py`: `TaskTemplate.group`
  (`ForeignKey("groups.Group", null=True, SET_NULL, related_name="task_templates")`),
  индекс `tasks_template_group`; миграция `tasks 0008_template_group` после
  `0007`, зависимость от `groups 0001`.
  `tests/test_task_flow_models.py::test_template_group_fk_and_set_null` —
  (FR-1006).
- [ ] T-22003 [code] `apps/groups/stand.py`: потоки удаляются вместе с группой;
  `apps/tasks/stand.py` не трогает группы; ссылка шаблона обнуляется
  `SET_NULL` только при физическом удалении в сбросе.
  `tests/test_task_flow_models.py::test_stand_reset_flow_after_group` —
  (FR-1012 / NFR-771).
- [ ] T-22004 [arch] Ворота: `tests/test_task_flow_models.py
  tests/test_groups_models.py tests/test_tasks_models.py
  tests/test_tasks_stand.py`; `makemigrations groups tasks --check --dry-run`;
  ревью и коммит — (FR-998 / FR-999 / FR-1006 / FR-1012).

## Этап 2. Поток, очередь, назначение и срок

- [ ] T-22005 [code] `apps/groups/services/flow.py` — публичный контракт
  групп: `settings_for`, `validate`, `save`, `disable`, `queue_for`,
  `assign_for_task`. Очередь — действующие `GroupMember` без владельца,
  порядок `Lower(user__full_name)`, `user__pk`; следующий после
  `last_assignee`; блокировка строки потока; пустая очередь — владелец
  и `fallback`; ручной режим — распределитель, иначе владелец; нет
  ни владельца, ни распределителя — `None`. Задачи не импортируют
  `TaskFlow` напрямую. `tests/test_task_flow_service.py`:
  `test_queue_order_excludes_owner_and_inactive`,
  `test_queue_order_case_insensitive_and_equal_names`,
  `test_twenty_tasks_rotate_three_members`,
  `test_single_candidate_repeats_without_losing_queue`,
  `test_member_left_skipped_and_tasks_kept`,
  `test_last_assignee_survives_membership_change`,
  `test_empty_queue_falls_back_to_owner`,
  `test_manual_mode_assigns_distributor`,
  `test_manual_distributor_unavailable_falls_back_to_owner`,
  `test_manual_distributor_and_owner_unavailable` — (FR-1000…FR-1003 / NFR-774).
- [ ] T-22006 [code] `apps/org/services/calendar.py`:
  `add_working_days(day, count, *, limit=5000)` — пакетно читает настройки
  и особые дни (не более одного запроса на год, не более 15 лет),
  перебирает не более `limit` календарных дней включительно, день `day`
  не считает; при исчерпании возвращает `None`.
  `tests/test_task_flow_service.py::test_deadline_adds_working_days_over_weekend_holiday_and_transfer`,
  `::test_deadline_365_on_five_day_week`,
  `::test_deadline_rare_one_day_week`,
  `::test_deadline_search_cap_raises_error`,
  `::test_deadline_unloaded_year`,
  `::test_deadline_query_count_constant` — (FR-1005 / NFR-775).
- [ ] T-22007 [code] `apps/tasks/services/flow.py` и
  `apps/tasks/services/tasks.py`: `apply(group, creator, *, deadline)`
  вызывает `assign_for_task` один раз и `add_working_days`;
  `tasks.create(..., flow_authorized=False)` при включённом потоке берёт
  исполнителя из `apply`, сам исключает назначенного из `members`
  (без `member_is_assignee`), проверка `_allowed_assignee` заменяется
  проверкой «действующий участник группы» (FR-1013); берёт разделяемый
  advisory-ключ групп до строки группы; при исчерпании срока поднимает
  `flow_deadline_unreachable`. `tests/test_task_flow_service.py`:
  `test_flow_assigns_member_without_tasks_assign`,
  `test_flow_assigns_different_unit_member`,
  `test_manual_assign_still_requires_tasks_assign`,
  `test_enable_or_edit_flow_does_not_reassign`,
  `test_explicit_deadline_preserved`,
  `test_assignment_query_count_constant`,
  `test_owner_unavailable_manual_create_error` — (FR-1001…FR-1005 / FR-1010 / FR-1013 / NFR-775 / NFR-776).
- [ ] T-22008 [code] `tests/test_task_flow_races.py`:
  `test_two_creates_get_next_two`,
  `test_failed_create_does_not_advance_queue`,
  `test_single_candidate_concurrent_repeats_allowed`,
  `test_member_change_serializes_with_assignment` — отдельные соединения
  приложения и точечная очистка, как в `test_groups_races.py` —
  (NFR-774).
- [ ] T-22009 [arch] Ворота: `tests/test_task_flow_service.py
  tests/test_task_flow_races.py tests/test_tasks_access.py
  tests/test_tasks_create.py tests/test_tasks_edit.py
  tests/test_groups_races.py`; ревью и коммит — (FR-1000…1005 / FR-1013 / NFR-774 / NFR-776).

## Этап 3. Шаблоны с группой

- [ ] T-22010 [code] `apps/tasks/services/templates.py`, `apps/tasks/views/template_pages.py`
  и HTML формы личного шаблона: `save_template` принимает и проверяет
  `group` (членство владельца, активность, отсутствие мягкого удаления);
  представление читает `group` из POST и отдаёт в форму; форма показывает
  только доступные неархивные группы и выбранную; подменённый POST с чужой
  группой отклоняется; личная доступность шаблонов SPEC-018 не меняется;
  `create_task_from_template` передаёт группу.
  `tests/test_task_flow_templates.py`:
  `test_template_saves_visible_group_only`,
  `test_template_group_archived_rejected`,
  `test_task_from_template_uses_flow`,
  `test_template_form_group_get_post`,
  `test_template_form_rejects_foreign_group` — (FR-1006 / FR-1007).
- [ ] T-22011 [code] `apps/tasks/services/template_runs.py`: `_create`
  передаёт `template.group`; весь экземпляр (создание, чек-листы, сдвиг
  указателя, запись успешного запуска) — в savepoint; при `TasksError`
  откат, затем внешняя транзакция пишет паузу и `denied`; уведомления —
  `transaction.on_commit`. Архив, удаление, потеря членства — причины
  `group_archived|group_missing|group_member_required`; при включённом
  потоке исполнитель шаблона не проверяется; при выключенном — прежняя
  пауза `assignee_dismissed`. `tests/test_task_flow_templates.py`:
  `test_run_creates_task_in_group_and_flow`,
  `test_dismissed_template_assignee_does_not_block_flow`,
  `test_flow_off_dismissed_assignee_pauses`,
  `test_flow_assignee_removed_from_coexecutors`,
  `test_template_explicit_deadline_wins`,
  `test_overdue_run_without_explicit_deadline_uses_creation_date`,
  `test_archived_group_pauses_without_duplicate`,
  `test_deleted_group_pauses_group_missing`,
  `test_owner_left_group_pauses`,
  `test_template_without_group_unchanged`,
  `test_checklist_failure_rolls_back_task_and_cursor`,
  `test_two_ticks_one_schedule_with_flow_no_duplicate`,
  `test_manual_resume_after_flow_pause` — (FR-1007 / NFR-778).
  `test_checklist_failure_rolls_back_task_and_cursor` проверяет исходы:
  нет задачи, нет продвижения курсора, нет успешной записи запуска,
  нет уведомления. `tests/test_task_flow_template_races.py`:
  `test_template_run_with_checklist_vs_archive`,
  `test_template_run_vs_member_removal`,
  `test_template_run_vs_owner_transfer` — отдельные соединения приложения,
  единый порядок блокировок — (NFR-778).
- [ ] T-22012 [arch] Ворота: `tests/test_task_flow_templates.py
  tests/test_task_flow_template_races.py
  tests/test_task_templates.py tests/test_task_template_runs.py
  tests/test_tasks_models.py tests/test_groups_races.py`; ревью и коммит —
  (FR-1006 / FR-1007 / NFR-778).

## Этап 4. Интерфейс и права

- [ ] T-22013 [code] `apps/groups/services/flow.py`: `validate`, `save`,
  `disable` — владелец и модератор, значения, идемпотентность, журнал
  `tasks.flow_enabled|flow_updated|flow_disabled`, `updated_at` для защиты
  от устаревшей формы. `apps/groups/views.py` и `urls.py`:
  `POST /groups/<id>/flow/` (действия `save|disable`), CSRF, ошибки полей.
  `tests/test_task_flow_views.py`:
  `test_owner_and_moderator_save_flow`, `test_member_read_only`,
  `test_outsider_closed_group_hidden`, `test_archived_group_read_only`,
  `test_csrf_and_stale_form_change_nothing`,
  `test_repeat_save_no_duplicate_audit`,
  `test_flow_audit_records_actions_without_task_text`,
  `test_archive_keeps_enabled_and_restore_returns_state`,
  `test_group_card_query_count_constant`,
  `test_group_list_query_count_constant` — (FR-998 / FR-999 / FR-1008 /
  FR-1009 / FR-1011 / FR-1012 / NFR-775 / NFR-776).
- [ ] T-22014 [code] Шаблоны: раздел «Поток» в карточке группы (отдельный
  `_flow.html`), форма режима/срока/распределителя, список очереди;
  подсказка в форме задачи при группе с потоком; стили
  `backend/static/groups/groups.css`; 360 px; CSP без встроенных `<style>`.
  `tests/test_task_flow_views.py::test_flow_section_renders_for_roles`,
  `::test_360_flow_section`, `::test_task_form_flow_hint`,
  `::test_existing_task_assignee_change_keeps_queue` —
  (FR-1004 / FR-1008 / NFR-777).
- [ ] T-22015 [arch] Ворота: `tests/test_task_flow_views.py
  tests/test_groups_views.py tests/test_date_field.py
  tests/test_tasks_list.py tests/test_permissions.py`; для портального
  виджета даты — `tests/test_date_field.py::test_every_portal_datefield_uses_portal_widget`;
  ревью и коммит — (FR-998…FR-1012 / NFR-775…NFR-777).

## Этап 5. Уведомления, браузер, приёмка

- [ ] T-22016 [code] `apps/tasks/notify_kinds.py`: вид
  `tasks.flow_no_assignee` (order 218, «В потоке некому назначить задачу»,
  портал и почта, доступность `tasks.use`, `object_ref`
  `tasks.task:<id>`, `still_relevant` существующего правила). Один вид
  не подавляет другой; дубли каждого вида запрещены. Обновить точные
  списки и счётчики в `tests/test_notify_catalog.py`,
  `tests/test_notify_catalog_2.py`, `tests/test_notify_prefs.py`,
  `tests/test_messenger_notify_2.py`,
  `tests/test_tasks_notify.py::test_eight_kinds_titles_orders_channels_and_external_text`;
  новый
  `tests/test_task_flow_notifications.py`:
  `test_assignment_to_owner_sends_both_kinds_once`,
  `test_no_duplicate_flow_no_assignee_on_retry`,
  `test_external_text_has_no_task_title` — (FR-1010 / NFR-779).
- [ ] T-22017 [code] Playwright `backend/tests/e2e/test_t22_flows.py`:
  `test_queue_assigns_next_and_sets_deadline`,
  `test_manual_distributor_and_fallback`,
  `test_empty_queue_fallback_and_notification`,
  `test_template_group_task_joins_flow`,
  `test_flow_settings_roles_and_archive`,
  `test_360_flow_section` — (FR-1000…1013 / NFR-777).
- [ ] T-22018 [arch] Полный серверный прогон на итоговом HEAD, четыре
  браузера, `specs/022-task-flows/acceptance.md` с таблицей
  `FR → T → тест → пункт` и проверками P1…P22 из SPEC-022, SDD и тесты
  инструментов; ревью и коммит — (все FR / NFR-774…779).
