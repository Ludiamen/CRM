---
id: TASKS-025
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-025
основан_на: PLAN-025 sha256:6acc91ae5c30a771fb631975a063f93cbc4f77abc9390bf46396c8d2e8339c01
подпись: Максим | 2026-12-03T19:29+03:00 | sha256:00db631addb722eff85fd374d4899607b1081215be44b3608f47f251a2c6cad6
---

# Задачи среза 025: отсутствия и согласование отпусков

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общим замком `crm-work/slice025/test.lock` (flock), потому
что база общая; долгие — `systemd-run --user` со статусом, логом и кодом
выхода. Сброс стенда — только по решению владельца. Секреты — `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml
--profile test run --rm -T test <файлы относительно backend/> -q`.
Шаблоны вроде `tests/test_sd_012_*.py` в docker-команду не передавать:
host-shell не раскрывает их из корня, а в контейнере второго раскрытия нет.
Список собирается на хосте: `docker compose ... run --rm -T test
$(cd backend && ls tests/test_sd_012_*.py) -q`, либо перечисляются точные
файлы. RED фиксируется как падение ожидаемого поведения, а не collection
error или синтаксическая ошибка.

## Этап 1. Модели, миграции, перенос и сброс

- [x] T-25001 [code] `apps/org/models.py`: `AbsenceType` (`code` unique,
  `title`, `order`, `active`, `requires_approval`, `system`, `created_at`,
  `updated_at`), `AbsenceSettings` (pk=1, `reason_retention_months` 1–120
  default 12, `history_retention_months` 12–120 default 36,
  `legacy_migrated_at`, `updated_at`, `updated_by` SET_NULL).
  Миграция `org 0003_absences` с зависимостями
  `{org 0002_initial_data, core 0020_groups_permissions}`; данные пяти
  типов и строки настроек.
  `tests/test_absence_models.py::test_types_seeded_and_system_hidden`,
  `::test_settings_defaults_and_ranges` — (FR-1037 / FR-1053).
- [x] T-25002 [code] `apps/org/models.py`: `Absence` (user PROTECT, type
  PROTECT, `start_date`, `end_date`, `state` pending/approved/rejected/
  cancelled, author PROTECT null, reason 500, approver SET_NULL null,
  `decided_at`, `decision_comment` 500, `version` default 1, `migrated`,
  `migrated_from_at`, `legacy_stage` preliminary/final null,
  `release_applied_at`, `release_epoch` default 1,
  `release_applied_epoch` null, `created_at`, `updated_at`) и
  `AbsenceReleaseTicket` (absence CASCADE, epoch, ticket_id, outcome,
  processed_at, unique `(absence, epoch, ticket_id)`); ограничения
  `end_date >= start_date`, допустимые состояния; индексы
  `org_absence_user_dates`, `org_absence_state_end`.
  `tests/test_absence_models.py::test_absence_dates_and_state_constraints`,
  `::test_release_ticket_unique`,
  `::test_absence_author_nullable_only_for_legacy` — (FR-1038 / FR-1039).
- [x] T-25003 [code] `apps/org/migrations/0003_absences.py`: RunPython
  переноса `core.User.unavailable_*` по FR-1049 — `legacy_stage`
  `preliminary`, `created_at` из `unavailable_at` или момент миграции,
  пустой автор допустим, разбиение 366, маркер `legacy_migrated_at`,
  исторические модели через `apps.get_model`, alias
  `schema_editor.connection.alias`, одна московская дата, атомарно.
  `tests/test_absence_migration.py::test_null_author_and_timestamp`,
  `::test_future_end_starts_at_migration_date`,
  `::test_archive_past_end_and_split_366`,
  `::test_repeat_uses_marker_without_duplicates`,
  `::test_clean_database_graph` — (FR-1049 / NFR-797).
- [x] T-25004 [code] `tests/test_absence_migration.py` — только проверки
  этапа 1 для `org 0003`: preliminary-записи, `legacy_stage`,
  `legacy_migrated_at`, граф до `core 0020`. Файл миграции `core 0021` и
  тесты сверки в этом этапе **не создаются**: они появляются в T-25033
  этапа 3 и не должны применяться ранним тестовым раннером.
  `tests/test_absence_migration.py::test_preliminary_marked_and_marker`,
  `::test_no_core_0021_before_cutover` — (FR-1049 / NFR-797).
- [x] T-25005 [code] `apps/org/stand.py`: удаление
  `AbsenceReleaseTicket`, `Absence`, `AbsenceType`, `AbsenceSettings` и
  повторное создание типов/настроек; `apps/org/audit_labels.py` — действия
  и подписи отсутствий; `apps/org/extensions.py` — регистрация
  `notification_kinds`, меню, `stand_reset` (без готовых видов этапа 5).
  `tests/test_absence_models.py::test_stand_reset_absences`,
  `tests/test_org_structure.py::test_stand_reset_order` — (FR-1037).
- [ ] T-25006 [arch] Ворота этапа 1: `python3 tools/sdd.py проверить`,
  `makemigrations org core --check --dry-run`,
  `tests/test_absence_models.py tests/test_absence_migration.py
  tests/test_org_structure.py`; независимое ревью
  `docs/reviews/CODE-025-stage1.md`; коммит — (FR-1037 / FR-1038 /
  FR-1049 / NFR-797).

## Этап 2. Согласующие и переходы состояний

- [x] T-25007 [code] `apps/org/services/approvers.py`:
  `eligible_approvers(employee, *, author, on_date=None)` — исключения на
  каждом уровне, прямые узлы, ближайший вышестоящий уровень по веткам,
  `org.manage`, пакетные запросы ≤3 на сотрудника; `can_decide(actor,
  absence)`; отказ при пустом наборе. `tests/test_absence_approvers.py`:
  `::test_direct_head_and_deputy`, `::test_multiple_memberships_levels`,
  `::test_excludes_employee_and_author_then_falls_back`,
  `::test_admin_fallback_and_empty_set`,
  `::test_dismissed_user_not_approver` — (FR-1042).
- [x] T-25008 [code] `apps/org/services/absences.py`: `create` — права
  FR-1040, пересечения под advisory-замком `org:absence:user:<id>`,
  состояние FR-1041 (отпуск/командировка pending даже от руководителя),
  отказ при отсутствии согласующего, версия 1, аудит
  `absence.created`, событие `org.absence_created`; уведомления —
  заготовки этапа 5. `tests/test_absence_service.py`:
  `::test_employee_creates_pending_vacation`,
  `::test_sick_and_unpaid_approved`,
  `::test_head_created_vacation_still_pending`,
  `::test_overlap_rejected_and_cancelled_ignored`,
  `::test_no_approver_blocks_vacation`,
  `::test_foreign_target_rejected` — (FR-1039 / FR-1040 / FR-1041).
- [x] T-25009 [code] `apps/org/services/absences.py`: `update`, `cancel`,
  `decide` — переходы FR-1046/1047, проверка версии, смена типа,
  возврат на согласование, отклонение с комментарием, первое решение
  окончательно, аудит `absence.updated/cancelled/approved/rejected`,
  события `org.absence_changed/decided/cancelled`.
  `tests/test_absence_service.py::test_pending_edit_and_type_change`,
  `::test_approved_edit_returns_to_pending`,
  `::test_reject_requires_comment`,
  `::test_stale_version_rejected`,
  `::test_cancelled_immutable` — (FR-1043 / FR-1046 / FR-1047).
- [x] T-25010 [code] `tests/test_absence_races.py` на отдельных соединениях
  PostgreSQL (`transaction=True` или `real_db`-фикстура, барьеры и
  ограниченные ожидания). Создание: две пересекающиеся заявки — одна
  строка и один успех, вторая получает отказ **пересечения** (`overlap`),
  не `stale_version`; нет второй строки, аудита и уведомлений.
  Решение/отмена и правка/решение одной исходной версии — ровно один
  переход, второй `stale_version`/`already_decided`, без повторных
  уведомлений. `::test_concurrent_overlap_one_wins_overlap_error`,
  `::test_decision_cancel_race_single_transition`,
  `::test_edit_decision_race_no_lost_update` — (NFR-794 / FR-1039 /
  FR-1046).
- [x] T-25011 [code] `apps/org/extensions.py` + `apps/org/apps.py`:
  подписка `access.changed` → `absences.resync_pending` (все pending
  порциями, не только переданные id), без готовых уведомлений этапа 5.
  `tests/test_absence_service.py::test_resync_all_pending_on_access_changed`
  — (FR-1050 / FR-1042).
- [ ] T-25012 [arch] Ворота этапа 2: `tests/test_absence_approvers.py
  tests/test_absence_service.py tests/test_absence_races.py
  tests/test_org_structure.py`; ревью `docs/reviews/CODE-025-stage2.md`;
  коммит — (FR-1039…FR-1047 / NFR-794).

## Этап 3. Занятость, возврат заявок, календарь, cutover

- [x] T-25013 [code] `apps/org/services/availability.py`:
  `is_unavailable`, `unavailable_ids` (один запрос, approved и дата
  покрыта), `busy_ranges` (московские полуоткрытые интервалы, обрезка
  окна, один запрос); `preliminary` игнорируются.
  `tests/test_absence_availability.py::test_pending_not_busy`,
  `::test_approved_covers_inclusive_dates`,
  `::test_unavailable_ids_one_query`,
  `::test_busy_ranges_clip_window` — (FR-1048 / NFR-793).
- [x] T-25014 [code] `apps/calendar/services/availability.py`:
  заменить чтение `unavailable_until` на `busy_ranges`; приватность —
  без типа/причины. `tests/test_calendar_planner.py` обновить:
  `::test_unavailable_day_is_busy_without_reason`,
  `::test_absence_busy_and_event_merge` — (FR-1048 / SPEC-016).
- [x] T-25015 [code] `apps/servicedesk/services/distribution.py`:
  `return_ticket_from` (ожидаемый ответственный после захвата),
  `release_for_user(user_id, until, *, epoch, absence_id, progress)` —
  одна заявка одна транзакция, `QueueRule` не удерживается между
  заявками; `on_availability_changed` принимает `source="absence"` и
  пропускает возврат. `org` реализует `is_done/mark_done` для своей
  `AbsenceReleaseTicket` и передаёт объект сервис-деску; `servicedesk`
  не импортирует чужую модель, `mark_done` вызывается в той же
  транзакции, что и возврат заявки.
  `tests/test_sd_012_distribution.py::test_release_skips_reassigned_ticket`,
  `::test_release_two_tickets_no_queue_rule_deadlock`,
  `::test_absence_event_does_not_double_release` — (FR-1048 / NFR-794).
- [x] T-25016 [code] `apps/org/services/absences.py`:
  `apply_activation`/`reset_activation` с `release_epoch`,
  `AbsenceReleaseTicket` и условным маркером; публикация
  `availability.changed` с `user_id`, `until`, `source="absence"`,
  `absence_id`, `epoch`; `apps/org/tasks.py::sync_absences` + регистрация
  в `config/cron.py` (`5 21 * * *`, maintenance, порции 100, догон).
  `tests/test_absence_availability.py::test_activation_progress_survives_partial_failure`,
  `::test_manual_reassign_back_not_returned_twice`,
  `::test_edit_between_return_and_marker_does_not_mark_new_version`,
  `::test_cron_catches_up_missed_start`,
  `tests/test_absence_service.py::test_availability_event_payload` —
  (FR-1048 / NFR-794).
- [x] T-25017 [code] Cutover runtime: убрать формы/POST и настоящую службу
  `core.services.accounts.set_availability`; удалить `org.services.availability.set_for_head`;
  удалить четыре поля из `core.models.User` (`apps/core/models/accounts.py:48-52`);
  убрать URL-регистрации и исходные шаблоны старых форм
  (`core/views/me.py`, `core/views/staff_actions.py`,
  `org/views/members.py` и их шаблоны); переписать
  `tests/test_sd_012_availability.py`, `tests/test_sd_012_distribution.py`,
  `tests/test_sd_012_models.py`, `tests/test_notify_admin.py`,
  `tests/support_servicedesk.py`, `tests/load/fill_tickets.py`,
  `tests/e2e/test_t12_03.py`,
  `servicedesk/management/commands/e2e_queue_links_seed.py` на отсутствия.
  Применить T-25033 (`core 0021`) со сверкой. Ворота этапа не зелёные —
  дальше не идти. `tests/test_absence_migration.py::test_runtime_fields_absent`,
  `::test_old_post_removed` — (FR-1049 / NFR-797).
- [x] T-25033 [code] `apps/core/migrations/0021_remove_unavailability.py`:
  зависимости `{core 0020, org 0003}`; RunPython финальной сверки legacy —
  удалить все `legacy_stage="preliminary"` пользователя, создать финальные
  записи по актуальному `User` (или ни одной), затем RemoveField четырёх
  полей. Миграция создаётся только здесь, после T-25017.
  `tests/test_absence_migration.py::test_extension_replaces_preliminary`,
  `::test_removed_mark_creates_no_final`,
  `::test_note_change_same_end_replaces`,
  `::test_normal_absences_untouched`,
  `::test_cutover_removes_fields` — (FR-1049 / NFR-797).
- [ ] T-25018 [arch] Ворота этапа 3: `tests/test_absence_availability.py
  tests/test_absence_races.py tests/test_sd_012_availability.py
  tests/test_sd_012_distribution.py tests/test_sd_012_models.py
  tests/test_calendar_planner.py tests/test_absence_migration.py`;
  ревью `docs/reviews/CODE-025-stage3.md`; коммит — (FR-1048 / FR-1049 /
  NFR-793 / NFR-794 / NFR-797).

## Этап 4. Интерфейс, права, CSV

- [x] T-25019 [code] `apps/org/services/absence_visibility.py`:
  `scope_ids(viewer)` — approved: свои + поддеревья; pending:
  `user_id=viewer OR author_id=viewer OR viewer в наборе`; rejected/
  cancelled: свои/автор/админ; один scope для карточки, CSV и
  `still_relevant`. `tests/test_absence_views.py::test_employee_sees_own_pending_created_by_head`,
  `::test_author_keeps_read_after_role_loss`,
  `::test_scope_queries_constant` — (FR-1044 / NFR-792).
- [x] T-25020 [code] `apps/org/views/absences.py` и `apps/org/urls.py`:
  `/absences/`, `/absences/new/`, `/absences/<id>/`,
  `/absences/<id>/edit/`, `/absences/<id>/cancel/`,
  `/absences/<id>/decide/`, `/settings/absences/`; CSRF, версия,
  права; меню «Отсутствия» order 25.
  `tests/test_absence_views.py::test_list_day_week_month_and_filters`,
  `::test_form_creates_and_edit_returns_to_pending`,
  `::test_decide_and_cancel_buttons_by_role`,
  `::test_settings_types_and_retention` — (FR-1044 / FR-1046 / FR-1052).
- [x] T-25021 [code] Шаблоны `templates/org/absences/`, внешний CSS
  `static/org/absences.css`, `_assets.html`; портальный виджет даты;
  360 px без горизонтальной прокрутки. Серверный тест проверяет только
  подключение внешнего CSS/виджета и структуру HTML; фактическую ширину
  проверяет Playwright при viewport 360 px.
  `tests/test_absence_views.py::test_360_assets_and_structure`,
  `tests/test_date_field.py` (без нативных дат) — (FR-1052 / NFR-798).
- [x] T-25022 [code] `apps/org/views/absences.py::export_csv`: `;`,
  защита формул, колонки сотрудник/тип/начало/конец/состояние, без
  причины и комментария, строки только по scope.
  `tests/test_absence_views.py::test_csv_formula_guard_and_no_reason`,
  `::test_csv_respects_scope` — (FR-1045 / NFR-795).
- [ ] T-25023 [code] `tests/test_absence_queries.py` и
  `crm-work/slice025/load/measure025.py`: 1 000 записей/200 сотрудников,
  20 и 500 pending, холодный и 5 тёплых прогонов, p50/p95,
  `CaptureQueriesContext`, бюджет ≤6 и порог **≤1 с**; `measure025.log`.
  `::test_query_budget_small_and_large`,
  `::test_measure_under_one_second`,
  `::test_busy_ranges_no_per_day_query` — (NFR-792 / NFR-793).
- [ ] T-25024 [arch] Ворота этапа 4: `tests/test_absence_views.py
  tests/test_absence_queries.py tests/test_date_field.py
  tests/test_absence_models.py`; ревью `docs/reviews/CODE-025-stage4.md`;
  коммит — (FR-1044 / FR-1045 / FR-1052 / NFR-792 / NFR-798).

## Этап 5. Уведомления и хранение

- [x] T-25025 [code] `apps/org/notify_kinds.py`: пять видов
  `org.absence_requested/created/decided/changed/cancelled`, порядок
  280–284, `events=()`, `still_relevant`, `available`,
  `external_text_of`; регистрация в `extensions`. Сервис создаёт
  уведомления через `dispatch.create_once` с
  `object_ref="org.absence:<pk>:<version>:<suffix>"` после фиксации.
  `tests/test_absence_notify.py::test_versioned_ref_no_duplicates`,
  `::test_two_versions_two_notifications`,
  `::test_still_relevant_revoked_after_role_loss`,
  `::test_external_text_has_no_type_dates_reason`; обновить реальные
  эталоны каталога `tests/test_notify_catalog.py` (TABLE, порядок 280–284)
  и `tests/test_notify_catalog_2.py` (точные строки матрицы 247–254,
  доступность, настройки, счётчики) — (FR-1050 / NFR-795 / NFR-796).
- [x] T-25026 [code] `access.changed` → `resync_pending`: уведомить только
  новых допустимых согласующих, не дублировать; отмена уведомляет
  текущий набор и фактического согласующего; создание руководителем
  уведомляет сотрудника. `tests/test_absence_notify.py::test_head_change_notifies_new_approver`,
  `::test_cancel_notifies_actual_approver`,
  `::test_created_by_head_notifies_employee` — (FR-1050).
- [x] T-25027 [code] `apps/org/tasks.py`: `purge_reasons`, `purge_history`
  по формуле `due = add_calendar_months(end_date, months)`, прижатие дня,
  `due <= today`, порции 500; регистрация в `config/cron.py`
  (`20 0 * * *`, maintenance). `tests/test_absence_retention.py::test_due_month_end_and_leap`,
  `::test_exact_due_day`, `::test_history_shorter_than_reason`,
  `::test_repeat_idempotent_and_audit_count_only` — (FR-1053 / NFR-799).
- [ ] T-25034 [code] Аудит и события FR-1051: `apps/org/audit_labels.py`
  — все действия `absence.created/updated/cancelled/approved/rejected/
  migrated/purged`, поля и значения; сервисы пишут журнал для создания,
  правки, отмены, решения, переноса и очистки; в журнале нет причины,
  комментария и типа «больничный»; события `org.absence_*` и
  `availability.changed` публикуются только после фиксации, при откате
  их нет. `tests/test_absence_audit.py::test_all_actions_have_labels`,
  `::test_no_reason_comment_or_sick_in_audit`,
  `::test_migration_and_purge_audit_counts_only`,
  `::test_events_post_commit_and_not_on_rollback` — (FR-1051 / NFR-795).
- [x] T-25028 [arch] Ворота этапа 5: `tests/test_absence_notify.py
  tests/test_absence_retention.py tests/test_absence_audit.py
  tests/test_notify_admin.py tests/test_notify_catalog.py
  tests/test_notify_catalog_2.py`; ревью
  `docs/reviews/CODE-025-stage5.md`; коммит — (FR-1050 / FR-1051 /
  FR-1053 / NFR-795 / NFR-796 / NFR-799).

## Этап 6. Браузеры, полный прогон, приёмка

- [ ] T-25029 [code] `backend/tests/e2e/test_t25_absences.py`: 6 сценариев
  (отпуск и согласование; больничный; создание руководителем и уход выше;
  отказ; CSV; 360 px) для Chromium, Firefox, Edge, Яндекс Браузера;
  `crm-work/slice025/browser/run-t25.sh`.
  `tests/e2e/test_t25_absences.py` — (P1…P16, P21, P24 для
  браузерных сценариев; P13/P18/P20/P25 остаются серверными,
  миграционными и нагрузочными проверками из плана; FR-1052 / NFR-798).
- [x] T-25030 [arch] Полный прогон:
  `systemd-run --user --unit=crm-full-025` с
  `crm-work/slice025/full.{status,log,exit}`, общий lock
  `crm-work/slice025/test.lock`; разбор падений, остановка при
  неожиданной регрессии — (NFR-792…799).
- [x] T-25031 [arch] Черновик `specs/025-absences/acceptance.md`:
  таблица FR → T → тест → пункт приёмки, ограничения, стенд, браузеры,
  полный прогон — (все FR/NFR).
- [ ] T-25032 [arch] Независимое ревью приёмки
  `docs/reviews/ACCEPT-025.md`; закрытие находок; передача владельцу —
  (все FR/NFR).
