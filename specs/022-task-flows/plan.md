---
id: PLAN-022
вид: план
статус: утверждён
версия: 2
зависит_от: SPEC-022, CONST, REF-MOD-TASK-FLOWS
основан_на: SPEC-022 sha256:2c914a99aa042b5f732cbabbb68f4768e45aec0bd507edebdddfbe9ccd7ffe22
подпись: Максим | 2026-12-02T08:15+03:00 | sha256:22e6a4f3acae014848421153f43bb8bbba991effcb6748926290ba2a6c7d26a9
---

# План среза 022: потоки и распределение задач

**Цель:** реализовать CAP-100 по SPEC-022: поток как настройка группы,
очередь и ручной распределитель, право потока на системное назначение,
срок по рабочему календарю, группа у шаблона и уведомление об исчерпании
очереди.

**Архитектура:** модель потока живёт в `apps.groups` рядом с группой.
`apps.groups.services.flow` — публичный контракт групп: настройки, очередь,
выбор исполнителя; `apps.tasks.services.flow` — оркестратор задач: срок
и вызов контракта групп. Задача и шаблон не импортируют модель `TaskFlow`
напрямую. Рабочий календарь даёт публичный пакетный расчёт в
`apps.org.services.calendar`. Новых приложений и прав нет.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright.
Новых внешних зависимостей нет.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| модуль-приложение | `TaskFlow` и операции состава — публичный сервис groups; tasks вызывает его, а не модели; календарь — публичный сервис org | нет |
| задачи не обходят SPEC-009 | поток подставляет исполнителя как системное действие по FR-1013; ручная постановка и правка идут обычными правилами | нет |
| группы не переопределяются | членство, роли, архив и конфиденциальность остаются SPEC-021 | нет |
| тест-на-требование | матрица P1…P22 → этап → точный тест в разделе «Проверка» | нет |
| пдн-152фз | в журнал и уведомления не попадают названия и описания задач, ФИО — только в портальном тексте | нет |
| интеграции-через-адаптеры | внешних систем нет | нет |

## Технический контекст

- `backend/apps/groups/` — группы, роли, карточка, архив, сброс стенда;
  здесь же модель `TaskFlow` и сервис потока.
- `backend/apps/tasks/` — задачи, шаблоны, расписания, список, уведомления;
  здесь оркестрация создания и расчёт срока.
- `backend/apps/org/services/calendar.py` — рабочий календарь; нужен новый
  публичный пакетный расчёт «прибавить N рабочих дней».
- `backend/apps/servicedesk/services/distribution.py` — образец очереди
  заявок; повторяется контракт, код не копируется.
- Все записи — в транзакции действия; длинные прогоны — `systemd-run`
  со статусом, логом и кодом выхода; тесты БД — под общей блокировкой.

## Порядок блокировок

Единый порядок для создания задачи, настроек потока, копирования чек-листов,
архива, изменения состава и передачи владения:

1. Исключительный ключ `tasks:time:access` — только там, где отзывается
   доступ к времени.
2. Advisory-ключ групп: **разделяемый** для создания задачи и копирования
   чек-листов внутри группы, **исключительный** для архива, восстановления,
   состава и передачи владения.
3. Строка группы.
4. Строка потока.
5. Строки задач и чек-листов по возрастанию `pk`.
6. Строки слотов времени.

Advisory-ключи берутся **до** строк; повышение разделяемого ключа
до исключительного после захвата строки запрещено. Поэтому `tasks.create`
при заданной группе берёт разделяемый ключ групп до `_group_for(..., lock=True)`,
а внешняя транзакция запуска шаблона берёт его ещё до создания задачи.
Архив и состав берут исключительный ключ до строки группы. Это снимает
цикл «строка группы → разделяемый ключ» против «исключительный ключ →
строка группы».

## Модель данных

- `groups.TaskFlow` (миграция `groups 0002_task_flow`):
  - `group` — `OneToOneField(groups.Group, CASCADE, related_name="flow")`;
  - `mode` — `queue|manual`; `enabled` — bool, по умолчанию False;
  - `workdays` — `PositiveSmallIntegerField`, 1–365;
  - `manual_distributor` — `ForeignKey(core.User, PROTECT, null=True)`;
  - `last_assignee` — `ForeignKey(core.User, SET_NULL, null=True, related_name="+")`;
  - `updated_by` — `ForeignKey(core.User, SET_NULL, null=True)`;
  - `created_at`, `updated_at`.
  - Ограничения: `groups_taskflow_group_uniq` (OneToOne), проверка
    `workdays BETWEEN 1 AND 365`, проверка «включённый ручной режим имеет
    распределителя».
  - `enabled` не меняется при архивации: архив блокирует распределение,
    восстановление возвращает прежнее состояние (FR-1012).
- `tasks.TaskTemplate.group` (миграция `tasks 0008_template_group`) —
  `ForeignKey(groups.Group, SET_NULL, null=True, related_name="task_templates")`.
  Существующие шаблоны остаются без группы. `SET_NULL` срабатывает только
  при физическом удалении в сбросе; мягко удалённая группа сохраняется
  в ссылке и даёт `group_missing`.
- Индексы: `groups_taskflow_enabled` не нужен (выборка по группе),
  `tasks_template_group` для карточки группы.
- Сброс стенда: `apps.groups.stand` удаляет потоки вместе с группами;
  `apps.tasks.stand` не трогает группы. Ссылка шаблона обнуляется `SET_NULL`.
  Группа удаляется мягко; физического каскада в срезе нет.

## Контракты

- `GET /groups/<id>/` — карточка группы с разделом «Поток»; видимость
  по SPEC-021. Закрывает FR-1008.
- `POST /groups/<id>/flow/` — сохранить или выключить поток; только владелец
  и модератор; действия `save|disable`; CSRF; устаревшее `updated_at` —
  ошибка без записи. Закрывает FR-998, FR-999, FR-1009, FR-1012.
- `GET /tasks/new/` — только создание: при группе с включённым потоком поле
  исполнителя заменяется подсказкой «Исполнителя назначит поток»; сервер
  всё равно проверяет поток. Карточка существующей задачи поле сохраняет:
  ручная смена исполнителя идёт по SPEC-009 и курсор очереди не меняет.
  Закрывает FR-1005, FR-1008, FR-1004.
- Публичный контракт `apps.groups.services.flow`:
  - `settings_for(group)` — поток, очередь и следующий для карточки;
  - `validate(actor, group, mode, workdays, distributor)` — права и значения;
  - `save(actor, group, ...)` / `disable(actor, group)` — журнал и идемпотентность;
  - `queue_for(group)` — действующие участники без владельца, порядок
    `Lower(full_name), pk`;
  - `assign_for_task(group, creator)` — единственная точка выбора:
    блокировка строки потока, следующий после `last_assignee` с переходом
    через конец, запись курсора, `(user, fallback)`. Вызывается внутри
    транзакции создания задачи.
- Публичный контракт `apps.org.services.calendar.add_working_days(day,
  count, *, limit=5000)` — дата через `count` рабочих дней, день `day`
  не считается; пакетно читает настройки и особые дни (не более одного
  запроса на год, не более 15 лет), перебирает не более `limit`
  календарных дней включительно; при исчерпании возвращает `None`.
- `apps.tasks.services.flow`:
  - `apply(group, creator, *, deadline)` — вызывает `assign_for_task`
    и `add_working_days`; возвращает исполнителя, признак резерва и срок;
  - `deadline_for_task(group, created_on)` — N рабочих дней или `None`;
  - при `None` поднимает `flow_deadline_unreachable` (FR-1005).
- Назначение потоком — системное основание FR-1013: постановщику нужны
  `tasks.use` и членство, исполнителю — действующее членство. Ручная форма
  и смена исполнителя этим основанием не пользуются.
- Шаблон с группой и включённым потоком: исполнитель потока важнее
  исполнителя шаблона, уволенный исполнитель шаблона не проверяется,
  назначенный очередник исключается из соисполнителей (FR-1007).
- Уведомления: `tasks.assigned` — исполнителю по правилам SPEC-009;
  `tasks.flow_no_assignee` (order 218) — владельцу группы, отдельно,
  `object_ref` `tasks.task:<id>`, портал и почта; закрывает FR-1010.

## Этапы

### 1. Модель, миграции, права и сброс — FR-998, FR-999, NFR-771, NFR-774

- Модели и миграции `groups 0002_task_flow`, `tasks 0008_template_group`;
  `groups 0002` зависит от `groups 0001` и пользователя, `tasks 0008` —
  от `tasks 0007` и `groups 0001`.
- Проверки значений в `TaskFlow.clean` и в сервисе; `manual_distributor`
  обязан быть действующим участником группы.
- RED: `tests/test_task_flow_models.py::test_one_flow_per_group`,
  `::test_workdays_range_and_manual_requires_distributor`,
  `::test_template_group_fk_and_set_null`,
  `::test_stand_reset_flow_after_group`.
- GREEN: модели, ограничения, регистрация в `apps.groups.stand`,
  обновление порядка сброса в тестах; `makemigrations --check` чист.

### 2. Поток, очередь, назначение и срок — FR-1000…FR-1005, FR-1013, NFR-774, NFR-776

- `apps.groups.services.flow`:
  - очередь — `GroupMember` без владельца, только `UserState.ACTIVE`;
    порядок `Lower(user__full_name)`, затем `user__pk` (номер сотрудника,
    не `GroupMember.pk`);
  - следующий после `last_assignee` с переходом через конец;
  - `select_for_update` строки потока; группа уже заблокирована вызовом
    `_group_for(..., lock=True)` в `tasks.create`;
  - пустая очередь — владелец группы и признак `fallback`;
  - ручной режим — распределитель, если он действующий участник; иначе
    владелец и `fallback`;
  - если нет ни владельца, ни распределителя — `None`, вызывающий
    поднимает ошибку (FR-1002/FR-1003).
- `tasks.create(..., flow_authorized=False)`: при включённом потоке группы
  **один раз** вызывает `tasks.services.flow.apply`; если назначенный
  сотрудник есть в `members`, `tasks.create` сам исключает его (не
  поднимает `member_is_assignee`); проверка `_allowed_assignee` заменяется
  проверкой «действующий участник группы» (FR-1013). Ручной вызов без
  потока идёт прежним путём.
- `tasks.create` при заданной группе берёт разделяемый advisory-ключ групп
  до строки группы; запуск шаблона берёт его ещё раньше (см. «Порядок
  блокировок»).
- Создание задачи, запись `last_assignee` и распределение — одна
  транзакция: отказ создания откатывает курсор. При двух и более
  кандидатах подряд идущие назначения не повторяются; один кандидат
  и резервный владелец могут повторяться (NFR-774).
- Срок: `add_working_days` с пакетным чтением календаря, день создания
  не считается, явный срок постановщика сохраняется; `None` — явная ошибка,
  ручная форма ошибается, расписание встаёт на паузу (NFR-775).
- RED: `tests/test_task_flow_service.py`:
  `test_queue_order_excludes_owner_and_inactive`,
  `test_queue_order_case_insensitive_and_equal_names`,
  `test_twenty_tasks_rotate_three_members`,
  `test_single_candidate_repeats_without_losing_queue`,
  `test_member_left_skipped_and_tasks_kept`,
  `test_last_assignee_survives_membership_change`,
  `test_empty_queue_falls_back_to_owner`,
  `test_owner_unavailable_manual_create_error`,
  `test_manual_mode_assigns_distributor`,
  `test_manual_distributor_unavailable_falls_back_to_owner`,
  `test_manual_distributor_and_owner_unavailable`,
  `test_flow_assigns_member_without_tasks_assign`,
  `test_flow_assigns_different_unit_member`,
  `test_manual_assign_still_requires_tasks_assign`,
  `test_enable_or_edit_flow_does_not_reassign`,
  `test_deadline_adds_working_days_over_weekend_holiday_and_transfer`,
  `test_deadline_365_on_five_day_week`,
  `test_deadline_rare_one_day_week`,
  `test_deadline_search_cap_raises_error`,
  `test_deadline_unloaded_year`,
  `test_explicit_deadline_preserved`,
  `test_deadline_query_count_constant`.
- GREEN: сервис групп, оркестратор задач, срок в org, вызов из
  `tasks.create`, тесты.
- `tests/test_task_flow_races.py`: `test_two_creates_get_next_two`,
  `test_failed_create_does_not_advance_queue`,
  `test_single_candidate_concurrent_repeats_allowed`,
  `test_member_change_serializes_with_assignment` — отдельные соединения
  приложения и точечная очистка, как в `test_groups_races.py` —
  (NFR-774).

### 3. Шаблоны с группой — FR-1006, FR-1007, NFR-778

- `TaskTemplate.group`; форма шаблона получает необязательный выбор группы
  (только группы, где владелец — участник, не архивные и не удалённые).
- `templates.save_template` проверяет группу; `templates.create_task_from_template`
  и `template_runs._create` передают `group` в `tasks.create`.
- `template_runs._run_one`: весь экземпляр — `tasks.create`, копирование
  чек-листов, сдвиг указателя расписания и запись успешного запуска —
  в одном savepoint. При `TasksError` savepoint откатывается, затем
  внешняя транзакция пишет паузу и запись `denied`; уведомления ставятся
  через `transaction.on_commit` после успешного savepoint. Отдельной
  проверки исполнителя шаблона при включённом потоке нет; при выключенном
  потоке действует прежняя пауза `assignee_dismissed` (SPEC-018/FR-958).
- Архивная или удалённая группа, потеря членства владельцем — пауза
  с причиной `group_archived|group_missing|group_member_required`,
  запись в историю и журнал; задача не создаётся.
- Назначенный потоком сотрудник исключается из соисполнителей шаблона
  внутри `tasks.create`, а не до вызова; повторного выбора исполнителя нет.
- RED: `tests/test_task_flow_templates.py`:
  `test_template_saves_visible_group_only`,
  `test_template_group_archived_rejected`,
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
  `test_manual_resume_after_flow_pause`,
  `test_template_form_group_get_post`,
  `test_template_form_rejects_foreign_group`.
  `test_checklist_failure_rolls_back_task_and_cursor` проверяет исходы:
  нет задачи, нет продвижения курсора, нет успешной записи запуска,
  нет уведомления.
- Форма личного шаблона: `views/template_pages.py` читает и сохраняет
  `group`, шаблон показывает выбор только доступных неархивных групп;
  подменённый POST с чужой группой отклоняется; личная доступность
  шаблонов SPEC-018 не меняется.
- `tests/test_task_flow_template_races.py`:
  `test_template_run_with_checklist_vs_archive`,
  `test_template_run_vs_member_removal`,
  `test_template_run_vs_owner_transfer` — отдельные соединения
  приложения, общий порядок блокировок.

### 4. Интерфейс и права — FR-1008, FR-1009, FR-1011, NFR-775, NFR-777

- Раздел «Поток» в карточке группы: состояние, режим, срок, очередь
  (или распределитель), последний назначенный; кнопки только у владельца
  и модератора; архив — только чтение. Архив не меняет `enabled`;
  восстановление показывает прежнее состояние (FR-1012).
- Форма: режим, рабочие дни, распределитель (только для ручного режима),
  включение; ошибки полей; `updated_at` для защиты от устаревшей формы.
- Подсказка в форме **новой** задачи при группе с потоком; подстановка
  через HTMX без нового запроса на каждую задачу. Карточка существующей
  задачи сохраняет поле исполнителя и ручную смену по SPEC-009; курсор
  очереди при этом не меняется.
- Стили — внешним файлом группы; 360 px; портальный виджет даты не нужен
  (дат в форме потока нет).
- RED: `tests/test_task_flow_views.py`:
  `test_owner_and_moderator_save_flow`,
  `test_member_read_only`,
  `test_outsider_closed_group_hidden`,
  `test_archived_group_read_only`,
  `test_csrf_and_stale_form_change_nothing`,
  `test_repeat_save_no_duplicate_audit`,
  `test_flow_audit_records_actions_without_task_text`,
  `test_archive_keeps_enabled_and_restore_returns_state`,
  `test_group_card_query_count_constant`,
  `test_flow_section_renders_for_roles`,
  `test_360_flow_section`,
  `test_task_form_flow_hint`,
  `test_existing_task_assignee_change_keeps_queue`.

### 5. Уведомления, браузер и приёмка — FR-1010, NFR-779

- `tasks.assigned` остаётся исполнителю с прежним исключением «не уведомлять
  автора»; `tasks.flow_no_assignee` — отдельное уведомление владельцу.
  Один вид не подавляет другой; дубли каждого вида запрещены. Новый вид:
  `object_ref` `tasks.task:<id>`, `still_relevant` существующего правила,
  доступность `tasks.use`, портал и почта, внешний текст постоянный.
- RED: `tests/test_notify_catalog.py`,
  `tests/test_notify_catalog_2.py`, `tests/test_notify_prefs.py`,
  `tests/test_messenger_notify_2.py`; новый
  `tests/test_task_flow_notifications.py`:
  `test_assignment_to_owner_sends_both_kinds_once`,
  `test_no_duplicate_flow_no_assignee_on_retry`,
  `test_external_text_has_no_task_title`.
- `backend/tests/e2e/test_t22_flows.py`:
  `test_queue_assigns_next_and_sets_deadline`,
  `test_manual_distributor_and_fallback`,
  `test_empty_queue_fallback_and_notification`,
  `test_template_group_task_joins_flow`,
  `test_flow_settings_roles_and_archive`,
  `test_360_flow_section`; прогон в Chromium, Firefox, Edge и Яндексе.
- Полный серверный прогон; приёмка — `specs/022-task-flows/acceptance.md`
  с таблицей FR → T → тест → пункт и проверками P1…P22.

## Интеграции

Внешних систем нет. Портальные уведомления идут существующими каналами
(`apps.notify`), внешний текст постоянный. Почта и мессенджер получают
только общий текст вида, без названия задачи, описания и ФИО.

## Проверка

| Проверка | Требование | Этап | Тест |
|---|---|---|---|
| P1 | FR-998 | 1, 4 | `test_task_flow_views.py::test_owner_and_moderator_save_flow` |
| P2 | FR-999 | 1 | `test_task_flow_models.py::test_workdays_range_and_manual_requires_distributor` |
| P3 | FR-1000 | 2 | `test_task_flow_service.py::test_queue_order_excludes_owner_and_inactive`, `::test_queue_order_case_insensitive_and_equal_names` |
| P4 | FR-1001 | 2 | `test_task_flow_service.py::test_twenty_tasks_rotate_three_members`, `::test_member_left_skipped_and_tasks_kept` |
| P5 | FR-1002 | 2 | `test_task_flow_service.py::test_empty_queue_falls_back_to_owner`, `::test_owner_unavailable_manual_create_error` |
| P6 | FR-1003 | 2 | `test_task_flow_service.py::test_manual_mode_assigns_distributor`, `::test_manual_distributor_unavailable_falls_back_to_owner`, `::test_manual_distributor_and_owner_unavailable` |
| P7 | FR-1004 | 2, 4 | `test_task_flow_service.py::test_enable_or_edit_flow_does_not_reassign`; `test_task_flow_views.py::test_existing_task_assignee_change_keeps_queue` |
| P8 | FR-1005 | 2, 3 | `test_task_flow_service.py::test_deadline_adds_working_days_over_weekend_holiday_and_transfer`, `::test_deadline_365_on_five_day_week`, `::test_deadline_rare_one_day_week`, `::test_deadline_search_cap_raises_error`, `::test_deadline_unloaded_year`, `::test_explicit_deadline_preserved`; `test_task_flow_templates.py::test_template_explicit_deadline_wins`, `::test_overdue_run_without_explicit_deadline_uses_creation_date` |
| P9 | FR-1006 | 1, 3 | `test_task_flow_templates.py::test_template_saves_visible_group_only`, `::test_template_group_archived_rejected`, `::test_deleted_group_pauses_group_missing`, `::test_owner_left_group_pauses`; `test_task_flow_models.py::test_template_group_fk_and_set_null` |
| P10 | FR-1007 | 3 | `test_task_flow_templates.py::test_run_creates_task_in_group_and_flow`, `::test_dismissed_template_assignee_does_not_block_flow`, `::test_flow_off_dismissed_assignee_pauses`, `::test_flow_assignee_removed_from_coexecutors`, `::test_template_without_group_unchanged` |
| P11 | FR-1008 | 4 | `test_task_flow_views.py::test_member_read_only`, `::test_outsider_closed_group_hidden`, `::test_archived_group_read_only`, `::test_flow_section_renders_for_roles` |
| P12 | FR-1009 | 4 | `test_task_flow_views.py::test_csrf_and_stale_form_change_nothing`, `::test_repeat_save_no_duplicate_audit` |
| P13 | FR-1010 | 5 | `test_task_flow_notifications.py::test_assignment_to_owner_sends_both_kinds_once`, `::test_no_duplicate_flow_no_assignee_on_retry`; `test_notify_catalog.py`, `test_notify_prefs.py`, `test_tasks_notify.py::test_eight_kinds_titles_orders_channels_and_external_text` |
| P14 | FR-1011 | 4 | `test_task_flow_views.py::test_flow_audit_records_actions_without_task_text` |
| P15 | FR-1012 | 1, 4 | `test_task_flow_views.py::test_archive_keeps_enabled_and_restore_returns_state`; `test_task_flow_models.py::test_stand_reset_flow_after_group` |
| P16 | FR-1013 | 2 | `test_task_flow_service.py::test_flow_assigns_member_without_tasks_assign`, `::test_flow_assigns_different_unit_member`, `::test_manual_assign_still_requires_tasks_assign` |
| P17 | NFR-774 | 2, 3 | `test_task_flow_races.py::test_two_creates_get_next_two`, `::test_failed_create_does_not_advance_queue`, `::test_single_candidate_concurrent_repeats_allowed`, `::test_member_change_serializes_with_assignment`; `test_task_flow_templates.py::test_checklist_failure_rolls_back_task_and_cursor` |
| P18 | NFR-775 | 2, 4 | `test_task_flow_service.py::test_deadline_query_count_constant`, `::test_assignment_query_count_constant`; `test_task_flow_views.py::test_group_card_query_count_constant`, `::test_group_list_query_count_constant` |
| P19 | NFR-776 | 2, 4 | `test_task_flow_service.py::test_manual_assign_still_requires_tasks_assign`; `test_task_flow_views.py::test_outsider_closed_group_hidden` |
| P20 | NFR-777 | 4, 5 | `test_task_flow_views.py::test_360_flow_section`, `::test_task_form_flow_hint`; `test_date_field.py::test_every_portal_datefield_uses_portal_widget`; `test_t22_flows.py::test_360_flow_section` |
| P21 | NFR-778 | 3 | `test_task_flow_templates.py::test_archived_group_pauses_without_duplicate`, `::test_two_ticks_one_schedule_with_flow_no_duplicate`, `::test_manual_resume_after_flow_pause`; `test_task_flow_template_races.py::test_template_run_with_checklist_vs_archive`, `::test_template_run_vs_member_removal`, `::test_template_run_vs_owner_transfer` |
| P22 | NFR-779 | 5 | `test_notify_catalog.py`, `test_notify_catalog_2.py`, `test_notify_prefs.py`, `test_messenger_notify_2.py`, `test_task_flow_notifications.py::test_external_text_has_no_task_title` |

Браузер: `backend/tests/e2e/test_t22_flows.py`, по 6 сценариев на браузер.
Нагрузка отдельным профилем не требуется: очередь — один запрос на поток,
число задач не влияет; запросы списка, карточки, назначения и календаря
замеряются на малом и большом наполнении.

## Риски

- **Гонка назначения** — две задачи одновременно могут получить одного
  исполнителя. Снимаем блокировкой строки потока и матрицей гонок.
- **Взаимоблокировка с архивом** — создание с чек-листом против архива.
  Снимаем единым порядком advisory → строка группы → поток → задачи
  и детерминированными гонками.
- **Откат шаблона** — ошибка после создания задачи. Снимаем savepoint
  на весь экземпляр, откатом курсора и чек-листов, уведомлениями
  после коммита.
- **Обход правил назначения** — системное назначение потоком не должно
  открыть ручную постановку чужим сотрудникам. Снимаем FR-1013,
  отдельным флагом и проверкой членства.
- **Регрессия шаблонов 018** — группа в шаблоне меняет путь создания
  задачи. Снимаем тестами расписаний, паузы и полным прогоном.
- **Счётчики уведомлений** — точные списки в тестах прежних срезов.
  Обновляем вместе с новым видом, как в срезах 016–021.
- **Рабочий календарь** — кэш отметок, перенесённые дни и редкая рабочая
  неделя. Тест на границе месяца, года, на празднике, N=365 и неделе
  с одним рабочим днём; при исчерпании 5000 дней — явная ошибка, без
  зацикливания и обрезки N.
