---
id: PLAN-023
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-023, CONST, REF-MOD-TASK-GANTT
основан_на: SPEC-023 sha256:0874c58ac5ab4902413296c212b66df714163ae8904d4aad4c24b6c112c1162b
подпись: Максим | 2026-12-02T17:45+03:00 | sha256:9bc87cbc6f0746d67db3cdf94b807bdaf94f80495596b95231b0aec1ce65a820
---

# План среза 023: диаграмма Ганта и связи задач

**Цель:** реализовать CAP-102 по SPEC-023: хранение четырёх типов связей,
проверка дублей, подзадач и циклов, раздел связей в карточке и диаграмма
Ганта только для чтения от даты создания до срока. Пересчёта дат нет.

**Архитектура:** модель связи живёт в `apps.tasks` рядом с задачей.
Сервис `apps/tasks/services/links.py` отвечает за права, цикл и журнал;
`apps/tasks/services/gantt.py` — только раскладка видимых задач и связей
для SVG; шаблон не содержит бизнес-логики. Новых приложений и прав нет.

**Стек:** Django, PostgreSQL, Django templates, серверный SVG, Playwright.
Новых внешних зависимостей нет.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| модуль-приложение | связь — модель задач, Гант — сервис задач; межмодульных импортов нет | нет |
| задачи не обходят SPEC-009 | видимость и `can_edit_fields` обеих задач; архив только чтение | нет |
| группы не переопределяются | архив группы блокирует связь через существующий guard | нет |
| тест-на-требование | P1…P19 → этап → точный тест в разделе «Проверка» | нет |
| пдн-152фз | журнал и ошибки не содержат названий/описаний невидимых задач | нет |
| интеграции-через-адаптеры | внешних систем нет | нет |

## Технический контекст

- `backend/apps/tasks/models.py` — задача, шаблоны, время, чек-листы.
- `backend/apps/tasks/services/access.py` — видимость, правка полей,
  архив группы.
- `backend/apps/tasks/services/card.py` — родитель и подзадачи одним
  запросом; сюда добавится пакетное чтение связей.
- `backend/apps/tasks/services/list.py` — видимость списка; Гант
  использует ту же `_visible`.
- `backend/apps/tasks/views/pages.py`, `urls.py`, `templates/tasks/`.
- Рабочий календарь не используется: шкала календарная, сроки не
  пересчитываются.

## Модель данных

- `tasks.TaskLink` (миграция `tasks 0009_task_links` после
  `0008_template_group`):
  - `task` — FK(`tasks.Task`, CASCADE, related_name="outgoing_links");
  - `depends_on` — FK(`tasks.Task`, CASCADE, related_name="incoming_links");
  - `type` — `ss|sf|fs|ff`, default `fs`;
  - `created_by` — FK(`core.User`, PROTECT);
  - `created_at`.
  - Ограничения: `UniqueConstraint(task, depends_on)` —
    `tasks_link_pair_uniq`; `CheckConstraint(task != depends_on)` —
    `tasks_link_not_self`; `CheckConstraint(type in ...)` —
    `tasks_link_type_valid`; индексы `depends_on` и `task`.
  - `Meta.default_permissions = ()`; тест проверяет, что после миграции
    у `TaskLink` нет стандартных `add/change/delete/view` прав.
- `tasks.stand.TABLES`: `tasks_tasklink` до `tasks_task`; каскад при
  удалении задач.
- Мягко удалённая задача (`deleted_at`) в связях не участвует: новые
  связи запрещены, старые не показываются; физическое удаление каскадно
  удаляет связи.

## Порядок блокировок

Все мутации графа идут в одном порядке:

1. Исключительный advisory-ключ `tasks:links` — до чтения графа; он
   сериализует создание и удаление связей и не даёт двум транзакциям
   замкнуть длинный цикл через непересекающиеся концы.
2. Разделяемый advisory-ключ групп (`access.lock_groups_read`), как
   у создания задачи, — до строк задач.
3. Строки двух задач по возрастанию `pk` (`select_for_update`).
4. Чтение/запись связей.

Архив и состав группы берут исключительный ключ групп до своей строки;
порядок «links → groups → tasks» не даёт цикла. После блокировок обе
задачи перечитываются, права и архив проверяются заново на свежих
строках. Мягкое удаление задачи (`soft_delete`) берёт тот же групповой
guard до строки; связь, созданная до удаления, сохраняется, но скрыта,
новая с удалённым концом невозможна.

## Контракты

- `POST /tasks/<id>/links/` — действие `create` (поля `depends_on`,
  `type`) или `delete` (`link`); CSRF; права обеих задач; ошибки полей.
  Отдельного `update` нет. Закрывает FR-1016…1019, FR-1026.
- `GET /tasks/gantt/` — страница месяца: `month=YYYY-MM`, `group`,
  `assignee`; `tasks.use`; видимость `list._visible`. Закрывает
  FR-1021…1023.
- Карточка `/tasks/<id>/` — раздел «Связи» с предшественниками,
  последователями и формой; невидимая вторая задача не раскрывается.
  Закрывает FR-1020.
- `apps.tasks.services.links`:
  - `visible_links(viewer, task)` — связи, у которых видны обе задачи;
  - `can_manage(viewer, task, other)` — `tasks.use`, видимость и
    `can_edit_fields` обеих, не архивная группа;
  - `create_link(actor, task, depends_on, type)` — транзакция, блокировка
    двух задач по `pk`, проверки себя, предка/потомка, обратной пары,
    цикла; запись и журнал;
  - `delete_link(actor, link)` — права обеих, удаление и журнал;
  - `check_cycle(task, depends_on)` — итеративный обход по уровням:
    dedup узлов, подсчёт просмотренных рёбер, лимит 1000 узлов и
    10 000 рёбер; чтение дополнительного элемента для обнаружения
    превышения; при неполном обходе — отказ без записи. Связи с мягко
    удалёнными концами в граф не входят.
- `apps.tasks.services.gantt`:
  - `month_bounds(month)` — первый и последний день месяца по Москве;
  - `created_date(task)` — `timezone.localtime(created_at, MSK).date()`,
    не `.date()` сырого значения; тот же перевод в SQL-отборе;
  - `rows(viewer, month, group=None, assignee=None)` — видимые задачи
    со сроком и пересечением интервала с месяцем; задачи без срока
    отдельным списком;
  - `layout(rows, links)` — координаты полос и связей для SVG;
    стрелки только между строками месяца; если срок раньше создания,
    полоса не рисуется, задача уходит в список «вне шкалы».
- Журнал: `tasks.link_created`, `tasks.link_deleted`; без названий задач.
- Уведомлений нет.

## Этапы

### 1. Модель, миграция и сброс — FR-1014, FR-1015, NFR-784

- `TaskLink`, миграция `tasks 0009_task_links` после `0008_template_group`;
  ограничения и индексы, имена ≤30.
- `apps/tasks/stand.py`: `tasks_tasklink` в `TABLES` до задачи.
- RED: `tests/test_task_links_models.py` — уникальность пары, запрет
  себя, тип по умолчанию и белый список, каскад при удалении задачи,
  каскад при мягком удалении? (мягкое удаление связи не трогает,
  проверяется в сервисе).
- GREEN: модель, миграция, сброс; `makemigrations tasks --check`.

### 2. Связи, права и цикл — FR-1016…FR-1019, FR-1024, FR-1026, NFR-780, NFR-784, NFR-785

- `services/links.py`: права обеих задач, архив, мягко удалённые,
  предок/потомок, обратная пара, цикл, журнал.
- Блокировка `tasks:links` → групп → двух задач по `pk` в одной
  транзакции; уникальное ограничение как последний барьер.
- Итеративный обход цикла с dedup и лимитом 1000 узлов/10 000 рёбер;
  обход дерева `parent` с защитой от повторов. Оба обхода расходуют
  единый бюджет операции: не более 1000 узлов и 10 000 рёбер суммарно;
  превышение — отказ без записи. Тест глубокого parent и комбинированного
  бюджета обязателен.
- RED: `tests/test_task_links_service.py`:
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
  `test_audit_has_no_titles`.
- `tests/test_task_links_races.py`: прямая и обратная пара; две попытки
  замкнуть цикл с общими концами; **длинный цикл через непересекающиеся
  пары концов** (`B→C` и `D→A`, параллельно `A→B` и `C→D`); создание
  против архива, soft_delete и отзыва группового доступа; удаление против
  создания. Барьеры через отдельные соединения и события.
- GREEN: сервис, вызовы, тесты; журнал без текста.

### 3. Карточка задачи — FR-1020, NFR-781, NFR-782

- `card_context` добавляет пакетно предшественников и последователей
  через `visible_links`; `templates/tasks/_links.html` в карточке.
- Пакетный контекст прав: одним проходом собираются видимые и
  редактируемые задачи-кандидаты, архив групп и структура; `can_manage`
  для кнопок и вариантов формы не делает запрос на каждую пару.
  Серверный POST перепроверяет права заново под блокировками.
- Форма: выбор видимой задачи (только доступные) и типа; удаление
  существующей; кнопки только при `can_manage`.
- Невидимая вторая задача не попадает в список и в ошибку.
- RED: `tests/test_task_links_views.py`: `test_card_shows_links_and_form`,
  `test_invisible_link_hidden`, `test_post_csrf_and_rights`,
  `test_delete_and_audit`, `test_archive_read_only`,
  `test_card_query_count_constant` — (FR-1020 / NFR-781 / NFR-782).
- GREEN: шаблон, представление, CSS; 360 px.

### 4. Диаграмма Ганта — FR-1021…FR-1023, NFR-783, NFR-785

- `services/gantt.py` + `views/gantt.py` + `templates/tasks/gantt.html`:
  месяц, фильтры группа/исполнитель, SVG-полосы от `created_date(task)`
  до `deadline`, стрелки между строками; задачи без срока — подсказка.
- SVG вместо inline-style: координаты в атрибутах, стили — внешний
  `static/tasks/gantt.css`; горизонтальная прокрутка только у шкалы.
- Ссылка «Диаграмма Ганта» на `/tasks/` (не новый пункт меню).
- RED: `tests/test_task_gantt_service.py` —
  `test_month_bounds_and_intersection`,
  `test_rows_exclude_no_deadline_and_invisible`,
  `test_created_date_moscow_month_boundary`,
  `test_deadline_before_created_goes_out_of_scale` (строки с таким
  интервалом классифицируются до фильтра пересечения),
  `test_layout_bars_and_links_only_visible`,
  `test_clipped_month`, `test_query_count_constant`;
  `tests/test_task_gantt_views.py` — `test_page_permissions_and_filters`,
  `test_360_and_external_css`, `test_no_closed_task_leak`.
- GREEN: сервис, SVG-шаблон, стили.

### 5. Браузер, нагрузка и приёмка — NFR-783, NFR-785

- `backend/tests/e2e/test_t23_gantt.py`: связь в карточке, запрет цикла,
  Гант месяца и фильтр, 360 px, невидимая задача.
- Замер 500 задач/1000 связей (`crm-work/slice023/load/`), серверный
  прогон, приёмка `specs/023-task-gantt/acceptance.md`.
- Ворота: все новые тесты + `test_tasks_*`, группы, полный прогон.

## Проверка

| Проверка | Требование | Этап | Тест |
|---|---|---|---|
| P1 | FR-1014 | 1 | `test_task_links_models.py::test_unique_pair_and_not_self`, `::test_cascade_on_task_delete` |
| P2 | FR-1015 | 1, 2 | `::test_default_type_and_choices`; `test_task_links_service.py::test_create_four_types_and_default` |
| P3 | FR-1016 | 2 | `test_rights_require_both_tasks_and_reject_archive` |
| P4 | FR-1017 | 1, 2 | `::test_unique_pair_and_not_self`; `test_self_reverse_and_duplicate_rejected` |
| P5 | FR-1018 | 2 | `test_parent_descendant_rejected_both_directions`, `test_direct_and_transitive_cycle_rejected`, `test_cycle_limit_nodes_and_edges`, `test_parent_depth_limit_and_shared_budget` |
| P6 | FR-1019 | 2 | `test_delete_requires_rights_and_is_idempotent` |
| P7 | FR-1020 | 3 | `test_card_shows_links_and_form`, `test_invisible_link_hidden` |
| P8 | FR-1021 | 4 | `test_page_permissions_and_filters`, `test_rows_exclude_no_deadline_and_invisible` |
| P9 | FR-1022 | 4 | `test_layout_bars_and_links_only_visible`, `test_clipped_month`, `test_created_date_moscow_month_boundary`, `test_deadline_before_created_goes_out_of_scale` |
| P10 | FR-1023 | 4 | `test_layout_bars_and_links_only_visible`, `test_no_closed_task_leak` |
| P11 | FR-1024 | 2 | `test_deadlines_status_assignee_and_reminders_unchanged` |
| P12 | FR-1025 | 2 | `test_audit_has_no_titles` |
| P13 | FR-1026 | 2, 3 | `test_rights_require_both_tasks_and_reject_archive`, `test_soft_deleted_end_hidden_and_inactive_in_graph`, `test_archive_read_only` |
| P14 | NFR-780 | 2 | `tests/test_task_links_races.py::test_concurrent_forward_and_reverse_one_survives`, `::test_long_cycle_disjoint_ends_one_survives`, `::test_archive_vs_create_one_outcome`, `::test_soft_delete_both_ends_one_outcome`, `::test_membership_revocation_vs_create_one_outcome`, `::test_delete_vs_archive_one_outcome` |
| P15 | NFR-781 | 3, 4 | `test_task_links_views.py::test_card_query_count_constant`, `::test_card_batch_rights_no_n_plus_one`; `test_task_gantt_service.py::test_query_count_constant`; `test_tasks_list.py::test_list_query_count_constant` |
| P16 | NFR-782 | 3, 4 | `test_invisible_link_hidden`, `test_no_closed_task_leak` |
| P17 | NFR-783 | 3, 4, 5 | `test_task_links_views.py::test_360_links_section`; `test_task_gantt_views.py::test_360_and_external_css`; E2E `test_t23_gantt.py::test_360_gantt` |
| P18 | NFR-784 | 2 | `test_task_links_service.py::test_cycle_limit_nodes_and_edges`; отдельные случаи 1000/1001 узла и 10 000/10 001 ребра |
| P19 | NFR-785 | 4, 5 | `test_query_count_constant`; фикстура 500 задач/1000 связей, команда `python3 crm-work/slice023/load/fill.py` и `measure.py`, порог 2 с и query-budget в отчёте `crm-work/slice023/load/measure.log` |

## Риски

- **Цикл в гонке** — две встречные связи могут образовать 2-цикл.
  Снимаем блокировкой обеих задач по `pk` и уникальным ограничением.
- **Глубокое дерево подзадач** — обход без рекурсии, лимит 1000;
  иначе риск переполнения стека.
- **Утечка названия** — связь с невидимой задачей не попадает в карточку,
  Гант, журнал и текст ошибки.
- **CSP и SVG** — никаких inline-стилей; координаты в атрибутах SVG,
  стили внешним файлом.
- **Большой месяц** — 500 задач; серверная раскладка и один запрос
  связей; цель 2 с.
- **Регрессия карточки/списка** — новые запросы только при наличии
  связей; тесты числа запросов.
