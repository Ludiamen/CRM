---
id: TASKS-026
вид: задачи
статус: утверждён
версия: 2
зависит_от: PLAN-026
основан_на: PLAN-026 sha256:054553c32ffc143cf113cf5a203b0f5588d8501439d1cb7b0d122c24264b8044
подпись: Максим | 2026-12-04T20:31+03:00 | sha256:c7e763ad2025dee3094ff3ec3ec706ecf12e33d2ddc6cdb7dc6f2bfd9ee64654
---

# Задачи среза 026: схема структуры, рабочие отчёты и автосообщения

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN тех же тестов, независимое ревью, коммит.
Прогоны БД — под общим замком `crm-work/slice026/test.lock` (flock), потому
что база общая; долгие — `systemd-run --user` со статусом, логом и кодом
выхода. Сброс стенда — только по решению владельца. Секреты — `***`.

Прогон из корня: `docker compose -p crm -f deploy/docker-compose.yml
--profile test run --rm -T test <файлы относительно backend/> -q`.
Шаблоны вроде `tests/test_report_*.py` в docker-команду не передавать:
host-shell не раскрывает их из корня, а в контейнере второго раскрытия нет.
Список собирается на хосте:
`docker compose ... run --rm -T test $(cd backend && ls tests/test_report_*.py) -q`,
либо перечисляются точные файлы. RED фиксируется как падение ожидаемого
поведения, а не collection error или синтаксическая ошибка.

Никаких секретов, приватных данных и production-конфигурации в задачах и
отчётах; тексты отчётов в журнал и уведомления не попадают.

## Этап 1. Модели, миграции, настройки и сброс

- [ ] T-26001 [code] `apps/org/models.py`: `WorkReport` (author PROTECT,
  `week_start`, `week_end_exclusive`, text, plans, state
  submitted/confirmed, `submitted_at`, `is_late`, confirmer SET_NULL,
  `confirmed_at`, rating positive/negative/none, comment 500, version
  default 1, `text_cleared_at`, `created_at`, `updated_at`; unique
  `(author, week_start)`, check `week_end_exclusive > week_start`,
  индексы из PLAN). `WorkReportRecipient` (report CASCADE, user PROTECT,
  basis head/deputy/manage, unit SET_NULL, unique `(report, user)`).
  `WorkReportSettings` (pk=1, `text_retention_months` 1–120 default 12,
  `history_retention_months` 12–120 default 36). `AnnouncementSettings`
  (pk=1, три bool default True). `AnnouncementLog`
  (transition_id UUID, event hire/dismiss, channel chat/feed,
  status pending/posted/skipped/failed, user PROTECT, created_at,
  unique `(transition_id, channel)`).
  `tests/test_report_models.py::test_work_report_constraints_and_defaults`,
  `::test_recipient_unique_and_basis`,
  `::test_settings_ranges_and_defaults`,
  `::test_announcement_log_unique` — (FR-1059 / FR-1061 / FR-1070 /
  FR-1073 / FR-1077).
- [ ] T-26002 [code] `apps/org/migrations/0004_reports_announcements.py`
  с зависимостями от `org 0003` и `core 0021`: таблицы, индексы,
  ограничения, строки `WorkReportSettings(pk=1)` и
  `AnnouncementSettings(pk=1)`. `apps/feed/models.py`: `Post.service`
  bool default False; `apps/feed/migrations/0004_post_service.py`.
  `tests/test_report_migration.py::test_clean_graph_and_settings_rows`,
  `::test_existing_posts_service_false`,
  `::test_reverse_migration` — (FR-1059 / FR-1076 / NFR-805).
- [ ] T-26003 [code] `apps/org/stand.py`, `audit_labels.py`,
  `extensions.py`: сброс новых таблиц и повторное создание строк
  настроек; подписи действий и объектов; регистрация без готовых меню и
  видов. `tests/test_report_models.py::test_stand_reset_reports`,
  `tests/test_org_structure.py::test_stand_reset_order` — (FR-1070 /
  FR-1073).
- [ ] T-26004 [arch] Ворота этапа 1: `python3 tools/sdd.py проверить`,
  `makemigrations org feed --check --dry-run`,
  `tests/test_report_models.py tests/test_report_migration.py
  tests/test_org_structure.py`; ревью `docs/reviews/CODE-026-stage1.md`;
  коммит — (FR-1059 / FR-1061 / FR-1070 / FR-1073 / FR-1077).

## Этап 2. Получатели, служба отчётов, версии и гонки

- [ ] T-26005 [code] `apps/org/services/approvers.py`:
  `eligible_with_basis(employee, *, author=None, allowed_states=None)` —
  основание head/deputy/manage и узел; `allowed_states` применяется
  **внутри каждого уровня до проверки пустоты**; `eligible_approvers`
  сохраняет прежнее поведение 025. `apps/org/services/reports.py`:
  `recipients_for`, `recipients_for_many` (один индекс на порцию),
  дедупликация и выбор основания по PLAN.
  `tests/test_report_recipients.py::test_direct_head_and_deputy`,
  `::test_invited_head_does_not_stop_fallback`,
  `::test_upstream_level_and_admin_fallback`,
  `::test_dedup_strongest_basis_and_path`,
  `::test_batch_many_no_per_user_queries` — (FR-1061 / NFR-802).
- [ ] T-26006 [code] `apps/org/services/reports.py`: `create` с
  `version=0`, проверкой недели (`week_end_exclusive`, Москва), срока
  сдачи 12:00, отметки опоздания, запрета будущей и истёкшей недели,
  снимка получателей; `update` с версией и неизменным снимком; журнал и
  события `org.report_submitted` / `org.report_updated` без текста.
  `tests/test_report_service.py::test_week_bounds_monday_and_noon`,
  `::test_late_flag_and_future_rejected`,
  `::test_duplicate_week_rejected`,
  `::test_snapshot_fixed_on_edit`,
  `::test_stale_version_rejected_without_side_effects`,
  `::test_audit_events_have_no_text` — (FR-1059 / FR-1060 / FR-1062 /
  FR-1069).
- [ ] T-26007 [code] `apps/org/services/reports.py`: `can_view`,
  `can_confirm`, `visible_reports`, `confirm`, `reopen`; оценки трех
  видов, комментарий, первое решение, очистка комментария при отмене,
  `org.report_confirmed` / `org.report_reopened`; `org.manage` читает
  все, но подтверждает только как получатель снимка/текущего набора.
  `tests/test_report_service.py::test_confirm_three_ratings`,
  `::test_second_confirm_rejected`,
  `::test_admin_head_confirms_outsider_admin_does_not`,
  `::test_reopen_clears_comment_and_version`,
  `::test_view_scope_and_404` — (FR-1063 / FR-1064 / FR-1065).
- [ ] T-26008 [code] `tests/test_report_races.py` на отдельных
  зафиксированных соединениях PostgreSQL. Использовать рабочую схему
  `test_absence_races.py` (фикстура `real_db` через
  `django_db_blocker`, очистка собственных записей под `migrate`,
  отдельные соединения); `transaction=True` не применять — он не
  работает с правами `crm_app`. Гонки этапа 2: две сдачи одной недели;
  правка против подтверждения; подтверждение против отмены — ровно один
  переход, второй отказ без уведомлений. Гонку очистки с правкой
  добавляет T-26011.
  `::test_duplicate_create_one_row`,
  `::test_edit_confirm_race_single_transition`,
  `::test_confirm_reopen_race` — (NFR-804 / FR-1062 / FR-1063).
- [ ] T-26009 [arch] Ворота этапа 2: `tests/test_report_models.py
  tests/test_report_recipients.py tests/test_report_service.py
  tests/test_report_races.py tests/test_absence_approvers.py`; ревью
  `docs/reviews/CODE-026-stage2.md`; коммит — (FR-1060…FR-1065 /
  NFR-804).

## Этап 3. Хранение, уведомления и cron

- [ ] T-26010 [code] `apps/org/notify_kinds.py`: три вида
  `org.report_submitted` (285), `org.report_confirmed` (286),
  `org.report_due` (287), `once=True`, `still_relevant` по трём разным
  форматам `object_ref`, безопасные внешние тексты; регистрация в
  `extensions`; служба создаёт только через `dispatch.create_once` после
  фиксации. `tests/test_report_notify.py::test_submitted_snapshot_recipients`,
  `::test_edit_no_second_submitted`,
  `::test_reconfirm_after_reopen_new_notification`,
  `::test_due_without_report_and_window`,
  `::test_external_text_without_content`,
  `::test_stale_link_404` — (FR-1067 / FR-1068 / NFR-803).
- [ ] T-26011 [code] `apps/org/services/dates.py`:
  `add_months` (выделение из `org.tasks._add_months`, поведение 025
  сохраняется). `apps/org/tasks.py::purge_reports`: очистка текста,
  планов и комментария при `add_months(week_end_exclusive, text)` и
  удаление при `add_months(week_end_exclusive, history)`; только для
  чтения после очистки; `AnnouncementLog` не удаляется; порции 500;
  журнал только количество.
  `tests/test_report_retention.py::test_text_cleared_including_comment`,
  `::test_cleared_read_only_and_old_week_rejected`,
  `::test_boundary_before_and_on_due`,
  `::test_short_month_boundary`,
  `::test_history_delete_and_log_survives`,
  `::test_idempotent_and_future_untouched`,
  `tests/test_report_races.py::test_purge_edit_race_stale` —
  (FR-1070 / NFR-805).
- [ ] T-26012 [code] `apps/org/tasks.py::report_reminders` и
  `backend/config/cron.py`: `0 6 * * *` (09:00 MSK) и `40 21 * * *`
  (00:40 MSK), очередь `maintenance`, `job_timeout` из PLAN; критерии
  FR-1066, окно до следующего понедельника, `create_once`.
  `tests/test_report_notify.py::test_reminder_monday_and_tuesday_catchup`,
  `::test_no_reminder_next_week`,
  `::test_no_reminder_for_new_user_or_unit`,
  `::test_after_submit_no_reminder`,
  `tests/test_deploy_files.py::test_cron_registrations_count` — (FR-1067 /
  NFR-804).
- [ ] T-26013 [code] Точные списки: каталог 62 → 65 и cron 38 → 40.
  Обновить `tests/test_notify_catalog.py`, `test_notify_catalog_2.py`,
  `test_notify_prefs.py`, `test_messenger_notify_2.py`,
  `test_org_permissions.py`, `test_notify_admin.py`,
  `test_deploy_files.py`, `test_messenger_deploy.py`,
  `test_tasks_deploy.py`, `test_lists_deploy.py`,
  `test_feed_deploy.py`, `test_notify_deploy.py`, `test_sd_deploy.py`,
  `test_kb_deploy.py`, `test_instructions_deploy.py`,
  `test_tasks_core_changes.py`, `test_instructions_core_changes.py`;
  сохранить точные наборы кодов и порядок, `POINTS` 31 не меняется.
  `tests/test_extensions.py::test_points_31`,
  `tests/test_notify_catalog.py::test_catalog_order_and_count_65` —
  (FR-1068 / NFR-807).
- [ ] T-26014 [arch] Ворота этапа 3: `tests/test_report_notify.py
  tests/test_report_retention.py tests/test_report_races.py
  tests/test_notify_catalog.py tests/test_notify_prefs.py
  tests/test_deploy_files.py tests/test_tasks_deploy.py
  tests/test_messenger_deploy.py tests/test_feed_deploy.py
  tests/test_notify_deploy.py tests/test_sd_deploy.py
  tests/test_kb_deploy.py tests/test_instructions_deploy.py`; ревью
  `docs/reviews/CODE-026-stage3.md`; коммит — (FR-1067…FR-1070 /
  NFR-803…NFR-807).

## Этап 4. Интерфейс отчётов и настроек

- [ ] T-26015 [code] `apps/org/views/reports.py` и `apps/org/urls.py`:
  `/reports/`, `/reports/new/`, `/reports/<pk>/`, `/reports/<pk>/edit/`,
  `/reports/<pk>/confirm/`, `/reports/<pk>/reopen/`; права видимости,
  версия в POST, фильтры недели/состояния/«Только мои подчинённые»,
  «не сдан» только для последней завершённой недели; карточка и фрагмент
  HTMX. `tests/test_report_views.py::test_list_filters_and_missing_last_week`,
  `::test_author_edits_submitted_only`,
  `::test_recipient_confirms_reopens`,
  `::test_outsider_404`,
  `::test_360_no_page_overflow`,
  `::test_form_uses_portal_week_widget_and_external_assets`,
  `tests/test_report_queries.py::test_report_list_1000_under_one_second`,
  `::test_report_list_constant_queries` — (FR-1065 / FR-1066 / FR-1071 /
  NFR-802 / NFR-808).
- [ ] T-26016 [code] `/reports/settings/` (`org.manage`): GET/POST,
  диапазоны 1–120 и 12–120, отказ постороннему, аудит «было/стало» без
  текста отчётов, новый срок применяется ближайшим ночным запуском.
  `tests/test_report_views.py::test_settings_rights_ranges_and_audit`,
  `::test_new_retention_applies_next_run` — (FR-1070).
- [ ] T-26017 [code] `apps/org/extensions.py`: пункт меню «Рабочие
  отчёты», order 26, `staff.view`; обновить точные списки меню 26 → 27:
  `test_permissions.py`, `test_org_permissions.py`,
  `test_lists_access.py`, `test_messenger_deploy.py`,
  `test_tasks_deploy.py`, `test_tasks_core_changes.py`,
  `test_instructions_deploy.py`.
  `tests/test_permissions.py::test_menu_report_item_order_26`,
  `tests/test_lists_access.py::test_menu_count_27`,
  `tests/test_instructions_deploy.py::test_admin_menu_count_27` —
  (FR-1071 / NFR-807).
- [ ] T-26018 [arch] Ворота этапа 4: `tests/test_report_views.py
  tests/test_report_queries.py tests/test_permissions.py
  tests/test_org_permissions.py tests/test_lists_access.py
  tests/test_date_field.py tests/test_instructions_deploy.py`;
  ревью `docs/reviews/CODE-026-stage4.md`; коммит — (FR-1065 /
  FR-1066 / FR-1070 / FR-1071 / NFR-802 / NFR-808).

## Этап 5. Схема структуры

- [ ] T-26019 [code] `apps/org/services/schema.py`: раскладка дерева
  (сверху вниз по `path`), карточки, прямые счётчики, руководители,
  заместители и данные для локального поиска; не больше двух запросов,
  без N+1. `tests/test_schema_views.py::test_cards_lines_and_direct_counts`,
  `::test_heads_deputies_and_dedup`,
  `::test_search_data_ready_locally` —
  `tests/test_report_queries.py::test_schema_query_budget_500_2000`,
  `::test_schema_build_under_two_seconds`,
  `::test_schema_constant_queries_small_and_large` —
  (FR-1055 / NFR-800 / NFR-802).
- [ ] T-26020 [code] `/structure/schema/` (`staff.view`, маршрут до
  `<int:unit_id>`), шаблон `templates/org/schema.html`, внешние
  `static/org/schema.css` и `schema.js`: масштаб, прокрутка, сброс,
  клавиатура, локальный поиск «е/ё», подсветка узла и обычного
  участника, несколько совпадений и членств, «Найти меня», без JS —
  ссылка на дерево, 360 px, `aria-label`, внешние файлы.
  `tests/test_schema_views.py::test_schema_access_and_no_edit_buttons`,
  `::test_no_js_fallback_and_external_assets`,
  `::test_360_canvas_only_scroll`,
  `::test_initial_response_under_1_5mb`,
  `tests/e2e/test_t26_reports_schema.py::test_schema_find_me_and_search`,
  `::test_schema_search_and_find_me_make_no_network_requests` —
  (FR-1054 / FR-1056 / FR-1057 / FR-1058 / NFR-801 / NFR-808).
- [ ] T-26021 [arch] Ворота этапа 5: `tests/test_schema_views.py
  tests/test_report_queries.py tests/test_org_structure.py`; ревью
  `docs/reviews/CODE-026-stage5.md`; коммит — (FR-1054…FR-1058 /
  NFR-800 / NFR-801).

## Этап 6. Автосообщения

- [ ] T-26022 [code] `apps/core/services/accounts.py` и `events.py`:
  `core.user_activated` только при переходе `invited → active`; повторное
  чтение пользователя под `select_for_update`; `transition_id` у
  активации и увольнения; `dismiss` проверяет состояние под блокировкой
  после замка корня. Расширить совместимо
  `notify.services.cleanup.on_dismissed` и
  `knowledge.services.subscriptions.on_user_dismissed`
  (`transition_id=None, **_`). `tests/test_announcements.py::test_activation_event_once`,
  `::test_stale_activation_no_event`,
  `::test_dismiss_payload_and_existing_subscribers_run` — (FR-1072).
- [ ] T-26023 [code] `apps/org/services/announcements.py`: настройки,
  каналы, `AnnouncementLog` с начальным `pending`, замок строки вне
  savepoint отправки, вложенный savepoint сообщения, `posted/skipped/
  failed`, терминальные статусы не понижаются, `IntegrityError`
  перечитывает строку, каналы независимы, отсутствие приложений и
  выключенный чат — пропуск. Подписки в `apps/org/apps.py`.
  `tests/test_announcements.py::test_hire_chat_and_feed`,
  `::test_dismiss_chat_only`,
  `::test_disabled_settings_and_missing_apps`,
  `::test_partial_failure_and_failed_status`,
  `::test_error_a_success_b_late_failed_keeps_posted`,
  `::test_same_transition_after_message_removal_no_duplicate`.
  Конкурентные проверки используют ту же зафиксированную схему, что
  T-26008 (`real_db`-helper через `django_db_blocker`, отдельные
  соединения, очистка зависимых строк аудита и журнала); `transaction=True`
  не применять — (FR-1073 / FR-1074 / FR-1075 / FR-1077 / NFR-806).
- [ ] T-26024 [code] `apps/feed/services/posts.py::publish_service` и
  `apps/feed`: `Post.service` в выдаче, «Мои», фильтре автора, поиске,
  уведомлениях комментариев и лайков; `visibility.can_edit/can_delete`
  и `posts.edit/delete` запрещают служебную запись; кнопки и меню
  скрыты; `task_source.seed` возвращает `None` для служебной записи;
  комментарии и лайки разрешены; ночная очистка ленты работает как
  раньше. `tests/test_feed_service_post.py::test_service_post_public_view`,
  `::test_author_actions_forbidden_for_author_and_moderator`,
  `::test_not_in_mine_author_filter_or_notifications`,
  `::test_task_source_blocked_server_side`,
  `::test_comments_likes_and_retention` — (FR-1076).
- [ ] T-26025 [code] `/settings/announcements/` (`org.manage`, ссылка со
  страницы структуры): три переключателя, права, аудит «было/стало».
  `tests/test_announcements.py::test_settings_page_and_audit` — (FR-1073).
- [ ] T-26026 [arch] Ворота этапа 6: `tests/test_announcements.py
  tests/test_feed_service_post.py` и реальные группы `test_feed_*.py`,
  `test_notify_*.py`, `test_kb_*.py` (23 файла; `test_knowledge_*` нет).
  Обязательный селектор
  `tests/test_kb_notify_2.py::test_dismissal_event_deletes_dismissed_employee_subscriptions`.
  Список раскрывается на хосте через `ls`, проверяется на непустоту;
  ревью `docs/reviews/CODE-026-stage6.md`; коммит — (FR-1072…FR-1077 /
  NFR-806).

## Этап 7. Стенд, браузеры, полный прогон, приёмка

- [ ] T-26027 [code] Подготовка стенда **до** E2E:
  `docker compose … build web`, миграции `org 0004` и `feed 0004` через
  сервис `migrate`, `build nginx`, затем пересоздать все используемые
  процессы портала: `web`, `web-heavy`, `nginx`, `scheduler`,
  `worker-mail`, `worker-notify`, `standtools` (E2E-админ).
  Старый scheduler хранит старое расписание, старые workers — старые
  функции; пересборки образа без пересоздания недостаточно.
  Проверить, что новый scheduler видит `report_reminders` и
  `purge_reports`, а `worker-mail`/`worker-notify` исполняют задания
  среза (пробный запуск в тестовой очереди). Сброс — только по решению
  владельца — (NFR-807).
- [ ] T-26028 [code] `backend/tests/e2e/test_t26_reports_schema.py`:
  схема, масштаб, «Найти меня», локальный поиск с перехватом сети
  (дополнительных запросов нет), 360 px; сдача отчёта, подтверждение с
  оценкой, отмена подтверждения, опоздание.
  `backend/tests/e2e/test_t26_announcements.py`: приём в чате и ленте,
  увольнение только в чате, скрытый автор. Прогон в Chromium, Firefox,
  Edge, Яндекс Браузере через скрипт `crm-work/slice026/browser/` —
  (FR-1054…FR-1058 / FR-1059…FR-1068 / FR-1074…FR-1076 / NFR-801).
- [ ] T-26029 [arch] Полный серверный прогон через
  `systemd-run --user --unit=crm-full-026` с
  `crm-work/slice026/full.status`, `full.log`, `full.exit`; общий замок
  `crm-work/slice026/test.lock`. Черновик
  `specs/026-structure-reports-announcements/acceptance.md` с таблицей
  FR → T → тест → пункт приёмки; отчёт
  `docs/reviews/ACCEPT-026.md` независимым ревьюером. Финальные ворота
  `python3 tools/sdd.py проверить` и
  `python3 -m unittest discover -s tools -p "test_*.py"`; отчёт
  `docs/reviews/TASKS-026.md`; коммит — (все FR/NFR / NFR-807 /
  NFR-808).
## Матрица P → задача → тест

| P | Задача | Тест или критерий GREEN |
|---|---|---|
| P1 | T-26019, T-26020 | `test_schema_views.py::test_schema_access_and_no_edit_buttons` |
| P2 | T-26019 | `test_schema_views.py::test_cards_lines_and_direct_counts` |
| P3 | T-26020 | `test_t26_reports_schema.py` (масштаб, прокрутка, сброс) |
| P4 | T-26020 | `test_schema_views.py::test_search_data_ready_locally`, E2E поиск |
| P5 | T-26020 | `test_schema_views.py::test_no_js_fallback_and_external_assets`, 360 px |
| P6 | T-26001 | `test_report_models.py` (поля, лимиты, одна запись) |
| P7 | T-26006 | `test_report_service.py::test_week_bounds_monday_and_noon`, опоздание |
| P8 | T-26005 | `test_report_recipients.py` (все уровни и дедупликация) |
| P9 | T-26006 | `test_report_service.py` (создание, правка, снимок, версия) |
| P10 | T-26007 | `test_report_service.py::test_confirm_three_ratings`, администратор-руководитель |
| P11 | T-26007 | `test_report_service.py::test_reopen_clears_comment_and_version` |
| P12 | T-26015 | `test_report_views.py::test_outsider_404`, фильтры и роли |
| P13 | T-26015 | `test_report_views.py::test_list_filters_and_missing_last_week` |
| P14 | T-26012 | `test_report_notify.py::test_reminder_monday_and_tuesday_catchup` |
| P15 | T-26010 | `test_report_notify.py` (три вида, адресаты, повтор) |
| P16 | T-26006, T-26007, T-26010 | журнал и события без содержимого |
| P17 | T-26011, T-26016 | `test_report_retention.py`, настройки и аудит |
| P18 | T-26015, T-26017 | меню, форма, `test_report_views.py` |
| P19 | T-26022 | `test_announcements.py::test_activation_event_once` |
| P20 | T-26025 | `test_announcements.py::test_settings_page_and_audit` |
| P21 | T-26023 | `test_announcements.py::test_hire_chat_and_feed`, E2E |
| P22 | T-26023 | `test_announcements.py::test_dismiss_chat_only`, E2E |
| P23 | T-26024 | `test_feed_service_post.py` (публичное поведение и запреты) |
| P24 | T-26023 | `test_announcements.py::test_same_transition_after_message_removal_no_duplicate` |
| P25 | T-26019 | `test_report_queries.py::test_schema_build_under_two_seconds`, `::test_schema_query_budget_500_2000` |
| P26 | T-26020 | `test_schema_views.py::test_initial_response_under_1_5mb`; E2E `::test_schema_search_and_find_me_make_no_network_requests` |
| P27 | T-26015 | `test_report_queries.py::test_report_list_1000_under_one_second`, `::test_report_list_constant_queries` |
| P28 | T-26006, T-26010, T-26015 | безопасные тексты, журнал и 404 |
| P29 | T-26008, T-26011, T-26023 | `test_report_races.py`, `test_announcements.py` (гонки) |
| P30 | T-26011 | `test_report_retention.py` (повтор, запрет наполнения) |
| P31 | T-26022, T-26023 | `test_announcements.py` (переход, каналы, сбой) |
| P32 | T-26013, T-26017, T-26027 | 65/27/40/31 и фактическое расписание |
| P33 | T-26015, T-26020, T-26028 | 360 px, внешние CSS/JS, виджет недели, подписи |
