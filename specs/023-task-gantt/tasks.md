---
id: TASKS-023
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-023
основан_на: PLAN-023 sha256:9bc87cbc6f0746d67db3cdf94b807bdaf94f80495596b95231b0aec1ce65a820
подпись: Максим | 2026-12-02T17:45+03:00 | sha256:f082db29b245a5d71526add1f2c1360d4646bf6bfe191103328f8303047e50e5
---

# Задачи среза 023: диаграмма Ганта и связи задач

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны БД —
под общей блокировкой (`../crm-work/slice005/stage2/test.lock` — соседний
файл проекта); длинные — `systemd-run` со статусом, логом и кодом выхода.
Сброс стенда — только по решению владельца. Данные синтетические.

## Этап 1. Модель, миграция и сброс

- [ ] T-23001 [code] `apps/tasks/models.py`: `TaskLink` (`task` FK CASCADE
  `outgoing_links`, `depends_on` FK CASCADE `incoming_links`, `type`
  `ss|sf|fs|ff` default `fs`, `created_by` PROTECT, `created_at`);
  `UniqueConstraint(task, depends_on)` `tasks_link_pair_uniq`,
  `CheckConstraint(task != depends_on)` `tasks_link_not_self`,
  проверка типа `tasks_link_type_valid`, индексы `depends_on` и `task`;
  `Meta.default_permissions = ()`; миграция `tasks 0009_task_links`
  после `0008_template_group`. `tests/test_task_links_models.py`:
  `test_unique_pair_and_not_self`, `test_default_type_and_choices`,
  `test_cascade_on_task_delete`, `test_indexes_and_stand_table`,
  `test_no_default_permissions` — (FR-1014 / FR-1015 / NFR-784).
- [ ] T-23002 [code] `apps/tasks/stand.py`: `tasks_tasklink` в `TABLES`
  до `tasks_task`; физическое удаление задачи каскадно удаляет связи;
  мягко удалённая задача связи сохраняет, но сервис их не показывает.
  `tests/test_task_links_models.py::test_stand_removes_links`;
  обновить `test_tasks_stand.py`, если список таблиц проверяется точно.
- [ ] T-23003 [arch] Ворота: `tests/test_task_links_models.py
  tests/test_tasks_models.py tests/test_tasks_stand.py`;
  `makemigrations tasks --check --dry-run`; ревью и коммит.

## Этап 2. Связи, права и цикл

- [ ] T-23004 [code] `apps/tasks/services/links.py`: `visible_links`,
  `can_manage`, `create_link`, `delete_link`, `check_cycle`,
  `check_ancestor`. Права: `tasks.use`, видимость и `can_edit_fields`
  обеих задач; архив группы только чтение; мягко удалённая задача
  не участвует; порядок `tasks:links` → groups shared → задачи по `pk`
  с повторной загрузкой/проверкой; итеративный обход с dedup и единым
  бюджетом 1000 узлов/10 000 рёбер; журнал
  `tasks.link_created/deleted` без названий.
  `tests/test_task_links_service.py`:
  `test_create_four_types_and_default`,
  `test_self_reverse_and_duplicate_rejected`,
  `test_parent_descendant_rejected_both_directions`,
  `test_direct_and_transitive_cycle_rejected`,
  `test_cycle_limit_nodes_and_edges`,
  `test_parent_depth_limit_and_shared_budget`,
  `test_convergent_paths_do_not_multiply`,
  `test_soft_deleted_end_hidden_and_inactive_in_graph`,
  `test_rights_require_both_tasks_and_reject_archive`,
  `test_invisible_task_not_disclosed`,
  `test_delete_requires_rights_and_is_idempotent`,
  `test_deadlines_status_assignee_and_reminders_unchanged`,
  `test_delete_idempotent_single_audit`,
  `test_audit_has_no_titles` — (FR-1016…FR-1019 / FR-1024…FR-1026 /
  NFR-780 / NFR-784).
- [ ] T-23005 [code] `tests/test_task_links_races.py`:
  `test_concurrent_forward_and_reverse_one_survives`,
  `test_long_cycle_disjoint_ends_one_survives` (B→C и D→A, параллельно
  A→B и C→D),
  `test_two_same_direction_one_survives`,
  `test_archive_vs_create_one_outcome`,
  `test_soft_delete_both_ends_one_outcome` (ребро до удаления может
  сохраниться и скрыться; после удаления новый конец не связывается),
  `test_membership_revocation_vs_create_one_outcome`,
  `test_delete_vs_archive_one_outcome`,
  `test_delete_vs_create_one_outcome` — отдельные соединения, барьеры,
  общая блокировка БД; один результат, отсутствие цикла и лишнего
  журнала — (NFR-780 / FR-1026).
- [ ] T-23006 [code] `apps/tasks/audit_labels.py`: подписи действий
  `tasks.link_created/deleted` и полей `predecessor`, `link_type`;
  `apps/tasks/notify_kinds.py` не меняется. Обновить точные словари
  `tests/test_tasks_audit.py` и `tests/test_audit.py`, если требуется.
- [ ] T-23007 [arch] Ворота: `tests/test_task_links_service.py
  tests/test_task_links_races.py tests/test_tasks_audit.py
  tests/test_audit.py tests/test_tasks_access.py`; ревью и коммит.

## Этап 3. Карточка задачи

- [ ] T-23008 [code] `card_context` и `templates/tasks/_links.html`:
  предшественники и последователи с типом, форма выбора задачи и типа,
  удаление; только `can_manage`; невидимая вторая задача скрыта;
  пакетный контекст прав (видимые/редактируемые кандидаты, архив групп,
  структура) — без запроса на каждую пару; POST перепроверяет права. `tests/test_task_links_views.py`:
  `test_card_shows_links_and_form`, `test_invisible_link_hidden`,
  `test_post_csrf_and_rights`, `test_delete_and_audit`,
  `test_archive_read_only`, `test_card_query_count_constant`,
  `test_card_batch_rights_no_n_plus_one`,
  `test_360_links_section` — (FR-1020 / NFR-781 / NFR-782 / NFR-783).
- [ ] T-23009 [code] `apps/tasks/views/actions.py` и `urls.py`:
  `POST /tasks/<id>/links/` (`create|delete`), CSRF, ошибки полей,
  редирект/фрагмент карточки; `templates/tasks/card.html` подключает
  `_links.html`. CSS — внешний файл задач/групп; без inline style.
- [ ] T-23010 [arch] Ворота: `tests/test_task_links_views.py
  tests/test_tasks_card_section.py tests/test_tasks_edit.py
  tests/test_date_field.py tests/test_permissions.py`; ревью и коммит.

## Этап 4. Диаграмма Ганта

- [ ] T-23011 [code] `apps/tasks/services/gantt.py`: `month_bounds`,
  `rows`, `layout`; месяц по Москве, `group`/`assignee`, видимость
  `list._visible`, задачи без срока и со сроком раньше создания отдельно,
  полосы от `created_date(task)` до `deadline` с обрезкой месяца, связи только между видимыми строками;
  SVG-координаты без inline style. `tests/test_task_gantt_service.py`:
  `test_month_bounds_and_intersection`,
  `test_rows_exclude_no_deadline_and_invisible`,
  `test_layout_bars_and_links_only_visible`,
  `test_clipped_month`,
  `test_created_date_moscow_month_boundary`,
  `test_deadline_before_created_goes_out_of_scale`,
  `test_query_count_constant` —
  (FR-1021…FR-1023 / NFR-781 / NFR-782 / NFR-785).
- [ ] T-23012 [code] `apps/tasks/views/gantt.py`, `urls.py`,
  `templates/tasks/gantt.html`, `static/tasks/gantt.css`: страница
  `/tasks/gantt/` с `month`, `group`, `assignee`, SVG-шкалой, подсказкой
  без срока; ссылка «Диаграмма Ганта» на `/tasks/`; 360 px, прокрутка
  только шкалы. `tests/test_task_gantt_views.py`:
  `test_page_permissions_and_filters`, `test_360_and_external_css`,
  `test_no_closed_task_leak`, `test_navigation_and_empty_month` —
  (FR-1021…FR-1023 / NFR-783).
- [ ] T-23013 [arch] Ворота: `tests/test_task_gantt_service.py
  tests/test_task_gantt_views.py tests/test_tasks_list.py
  tests/test_permissions.py tests/test_date_field.py`; добавить
  `tests/test_tasks_list.py::test_list_query_count_constant` (NFR-781),
  затем ревью и коммит.

## Этап 5. Браузер, нагрузка, приёмка

- [ ] T-23014 [code] Playwright `backend/tests/e2e/test_t23_gantt.py`:
  `test_add_link_and_reject_cycle`,
  `test_gantt_month_and_group_filter`,
  `test_invisible_task_not_shown`,
  `test_360_gantt`,
  `test_archive_read_only` — четыре браузера.
- [ ] T-23015 [arch] Замер 500 задач/1000 связей: фикстура
  `crm-work/slice023/load/fill.py`, замер `measure.py`, команда
  `python3 measure.py --tasks 500 --links 1000`, измеряется полное
  построение страницы Ганта, порог 2 с, query-budget — в
  `crm-work/slice023/load/measure.log`; полный серверный прогон
  `systemd-run --user --unit=crm-full-023` с
  `crm-work/slice023/{full.log,full.status,full.exit}`; четыре браузера;
  приёмка; SDD/инструменты. Регрессии точно:
  `tests/test_tasks_*.py tests/test_groups_*.py
  tests/test_task_flow_*.py tests/test_task_template*.py
  tests/test_audit*.py`; перед повтором проверить существующий
  процесс/статус; HANDOFF.
