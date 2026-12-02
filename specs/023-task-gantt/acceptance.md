---
id: ACCEPT-023
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-023, PLAN-023, TASKS-023
исполнитель: DeepSeek Flash (оркестратор)
дата: 2026-12-02
---

# Приёмка среза 023: диаграмма Ганта и связи задач (CAP-102)

Срез реализован по подписанным SPEC-023, PLAN-023, TASKS-023:
связи четырёх типов с проверкой цикла и подзадач, раздел связей
в карточке, диаграмма Ганта только для чтения от даты создания до срока.
Пересчёта дат, перетаскивания и плановых дат начала/конца нет.

## Этапы и ревью

| Этап | Задачи | Отчёт | Итог |
|---|---|---|---|
| 1. Модель и миграция | T-23001…03 | `docs/reviews/CODE-023-stage1.md` | годен |
| 2. Связи и цикл | T-23004…07 | `docs/reviews/CODE-023-stage2.md` | годен |
| 3. Карточка | T-23008…10 | `docs/reviews/CODE-023-stage3.md` | годен |
| 4. Диаграмма | T-23011…13 | `docs/reviews/CODE-023-stage4.md` | годен |
| 5. Браузеры/нагрузка | T-23014…15 | этот отчёт | — |

Проверки кода выполнил `DeepSeek V4.1 Flash 1017` по прямому поручению
владельца 2026-12-02; это ниже класса автора (`openai/gpt-6.1-sol`)
и не является штатным независимым ревью. Это относится ко всем этапам,
включая этап 2; ограничение зафиксировано в отчётах этапов.

## Трассировка FR/NFR → тест

| Требование | Тест |
|---|---|
| FR-1014 | `test_task_links_models.py::test_unique_pair_and_not_self`, `::test_cascade_on_task_delete` |
| FR-1015 | `::test_default_type_and_choices`; `test_task_links_service.py::test_create_four_types_and_default` |
| FR-1016 | `test_task_links_service.py::test_rights_require_both_tasks_and_reject_archive` |
| FR-1017 | `::test_self_reverse_and_duplicate_rejected` |
| FR-1018 | `::test_parent_descendant_rejected_both_directions`, `::test_direct_and_transitive_cycle_rejected`, `::test_cycle_limit_nodes_and_edges`, `::test_parent_depth_limit_and_shared_budget` |
| FR-1019 | `::test_delete_requires_rights_and_is_idempotent`, `::test_delete_idempotent_single_audit` |
| FR-1020 | `test_task_links_views.py::test_card_shows_links_and_form`, `::test_invisible_link_hidden` |
| FR-1021 | `test_task_gantt_views.py::test_page_permissions_and_filters` |
| FR-1022 | `test_task_gantt_service.py::test_layout_bars_and_links_only_visible`, `::test_clipped_month`, `::test_created_date_moscow_month_boundary`, `::test_deadline_before_created_goes_out_of_scale` |
| FR-1023 | `::test_layout_bars_and_links_only_visible`; `test_task_gantt_views.py::test_no_closed_task_leak` |
| FR-1024 | `test_task_links_service.py::test_deadlines_status_assignee_and_reminders_unchanged` |
| FR-1025 | `::test_audit_has_no_titles` |
| FR-1026 | `::test_rights_require_both_tasks_and_reject_archive`, `::test_soft_deleted_end_hidden_and_inactive_in_graph`; `test_task_links_views.py::test_archive_read_only` |
| NFR-780 | `test_task_links_races.py` (8 гонок) |
| NFR-781 | `test_task_links_views.py::test_card_query_count_constant`, `::test_card_batch_rights_no_n_plus_one`; `test_task_gantt_service.py::test_query_count_constant`; `test_tasks_list.py::test_list_query_count_constant` |
| NFR-782 | `test_task_links_views.py::test_invisible_link_hidden`; `test_task_gantt_views.py::test_no_closed_task_leak` |
| NFR-783 | `test_task_links_views.py::test_360_links_section`; `test_task_gantt_views.py::test_360_and_external_css`; E2E `test_t23_gantt.py::test_360_gantt` |
| NFR-784 | `test_task_links_service.py::test_cycle_limit_nodes_and_edges`, `::test_parent_depth_limit_and_shared_budget` |
| NFR-785 | `test_task_gantt_service.py::test_500_tasks_1000_links_under_two_seconds` |

## Браузеры

`backend/tests/e2e/test_t23_gantt.py`, по 5 сценариев:

| Браузер | Результат | Каталог |
|---|---|---|
| Chromium | 5 passed | `crm-work/slice023/browser/chromium-20261202-185736/` |
| Firefox | 5 passed | `crm-work/slice023/browser/firefox-20261202-185948/` |
| Microsoft Edge | 5 passed | `crm-work/slice023/browser/edge-20261202-190223/` |
| Яндекс Браузер | 5 passed | `crm-work/slice023/browser/yandex-20261202-190431/` |

Сценарии: связь и отказ цикла; месяц и фильтр группы; скрытая задача;
360 px; архив только для чтения. Первый Chromium-прогон упал из-за
404 статики стенда (`gantt.css`/`links.css`); после сборки образа
`nginx` повторный прогон зелёный. Тест не ослаблялся.

## Нагрузка NFR-785

`test_500_tasks_1000_links_under_two_seconds`: 502 задачи и 1000 связей;
`rows` + `layout` — **0,078557–0,100674 с** в двух прогонах, SQL **4 → 4**
(не растёт), порог 2 с; тест транзакционный. Значение 0,100674 с и команда
сохранены в `crm-work/slice023/load/measure.log`. Измерена серверная раскладка,
а не полный HTTP-рендер страницы: это ограничение NFR-785, полный браузерный
замер отдельно не проводился.

## Полный серверный прогон

`crm-work/slice023/full.log` — **5659 прошли, 0 упали, 3 сняты
со сбора**, 3 предупреждения (1:07:56). Предупреждения — `PytestWarning`
о пустом `match` в трёх прежних тестах моделей сервис-деска
(`test_sd_012_models.py`: очередь, наблюдатели, оценка), к срезу
не относятся.

## Ограничения

- Пересчёта дат, перетаскивания, плановых начала/конца, шаблонов
  и тарифа в срезе нет по SPEC-023.
- Связь с мягко удалённым концом сохраняется, но не показывается
  и не удаляется сервисом; SPEC этого не требует (низкое замечание).
- Повторное удаление связи через POST может вернуть ошибку вместо
  успеха (низкое замечание этапа 3); данные и журнал не страдают.
- «360 px» проверен браузером; серверный тест — дополнение.
- Стенд обновлён без сброса; миграция `tasks 0009` применена, синтетика
  016–023 остаётся.
- Известный дрейф `instructions.InstructionReminder.stage` вне среза.
- Ревью кода — DeepSeek Flash по поручению владельца, ниже класса автора;
  это ограничение независимости, а не отказ от проверки.

## Итог

Владелец принял срез 2026-12-02 с ограничениями.

Срез 023 реализован и проверен: серверные тесты, восемь гонок, четыре
браузера, нагрузочная раскладка и журнал. Приёмка владельцем и `git push`
остаются за владельцем.
