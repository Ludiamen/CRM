---
id: ACCEPT-022
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-022, PLAN-022, TASKS-022
исполнитель: DeepSeek Flash (оркестратор)
дата: 2026-12-02
---

# Приёмка среза 022: потоки и распределение задач (CAP-100)

Срез реализован по подписанным SPEC-022, PLAN-022 и TASKS-022.
Документы эталона и спецификации подписаны владельцем 2026-12-02,
код — этапы 1–5a, браузерные сценарии — этап 5b. CAP-100 закрывает
автоматическое распределение новых задач группы по очереди или вручную;
режимы «самостоятельно» и «по правилам автоматизации» остаются вне среза.

## Этапы и ревью

| Этап | Задачи | Ревью | Итог |
|---|---|---|---|
| 1. Модель, миграции, сброс | T-22001…03 | `docs/reviews/CODE-022-stage1.md` | годен; одна низкая (имя OneToOne в плане) |
| 2. Очередь, назначение, срок | T-22005…08 | `docs/reviews/CODE-022-stage2.md` | годен; три низких |
| 3. Шаблон с группой и savepoint | T-22010…11 | `docs/reviews/CODE-022-stage3.md` | годен; две низких |
| 4. Интерфейс, права, журнал | T-22013…14 | `docs/reviews/CODE-022-stage4.md` | годен; две низких |
| 5a. Уведомление об исчерпании | T-22016 | `docs/reviews/CODE-022-stage5a.md` | участок годен |
| 5b. Браузеры и приёмка | T-22017…18 | этот отчёт | — |

Ревью этапов выполнил `deepseek/deepseek-v4-pro`; автор кода —
`openai/gpt-6.1-sol`, семейства разные (разрешение владельца 2026-12-02).
В отчёте этапа 5a поле `исполнитель` исправлено на ревьюера
`deepseek/deepseek-v4-pro`: автор кода и проверяющий были перепутаны
в метаданных, тело отчёта называло обоих верно. Документы проверял
`openai/gpt-6.1-sol`; автор — DeepSeek Flash.

## Трассировка FR/NFR → задача → тест → пункт

| Требование | Задача | Тест | Пункт |
|---|---|---|---|
| FR-998 поток как настройка группы, вкл/выкл | T-22001, T-22013 | `test_owner_and_moderator_save_flow`, `test_one_flow_per_group` | P1 |
| FR-999 режим, 1–365, ручной распределитель | T-22001, T-22013 | `test_workdays_range_and_manual_requires_distributor` | P2 |
| FR-1000 очередь без владельца, active, порядок | T-22005 | `test_queue_order_excludes_owner_and_inactive`, `test_queue_order_case_insensitive_and_equal_names` | P3 |
| FR-1001 следующий после последнего, круг | T-22005 | `test_twenty_tasks_rotate_three_members`, `test_member_left_skipped_and_tasks_kept` | P4 |
| FR-1002 пустая очередь и недоступный владелец | T-22005, T-22007 | `test_empty_queue_falls_back_to_owner`, `test_owner_unavailable_manual_create_error` | P5 |
| FR-1003 ручной режим и потеря распределителя | T-22005 | `test_manual_mode_assigns_distributor`, `test_manual_distributor_unavailable_falls_back_to_owner`, `test_manual_distributor_and_owner_unavailable` | P6 |
| FR-1004 не переназначает старые задачи | T-22007, T-22014 | `test_enable_or_edit_flow_does_not_reassign`, `test_existing_task_assignee_change_keeps_queue` | P7 |
| FR-1005 срок по рабочим дням | T-22006, T-22007 | `test_deadline_adds_working_days_over_weekend_holiday_and_transfer`, `test_deadline_365_on_five_day_week`, `test_deadline_rare_one_day_week`, `test_deadline_search_cap_raises_error`, `test_deadline_unloaded_year`, `test_explicit_deadline_preserved`; `test_template_explicit_deadline_wins`, `test_overdue_run_without_explicit_deadline_uses_creation_date` | P8 |
| FR-1006 необязательная группа шаблона | T-22010 | `test_template_saves_visible_group_only`, `test_template_group_archived_rejected`, `test_deleted_group_pauses_group_missing`, `test_owner_left_group_pauses` | P9 |
| FR-1007 поток важнее исполнителя шаблона | T-22011 | `test_run_creates_task_in_group_and_flow`, `test_dismissed_template_assignee_does_not_block_flow`, `test_flow_off_dismissed_assignee_pauses`, `test_flow_assignee_removed_from_coexecutors`, `test_template_without_group_unchanged` | P10 |
| FR-1008 карточка, роли, архив | T-22013, T-22014 | `test_member_read_only`, `test_outsider_closed_group_hidden`, `test_archived_group_read_only`, `test_flow_section_renders_for_roles` | P11 |
| FR-1009 POST/CSRF, устаревшая форма, повтор | T-22013 | `test_csrf_and_stale_form_change_nothing`, `test_repeat_save_no_duplicate_audit` | P12 |
| FR-1010 назначение и исчерпание очереди | T-22016 | `test_assignment_to_owner_sends_both_kinds_once`, `test_no_duplicate_flow_no_assignee_on_retry`, `test_external_text_has_no_task_title` | P13 |
| FR-1011 журнал без текста задачи | T-22007, T-22013 | `test_flow_audit_records_actions_without_task_text` | P14 |
| FR-1012 архив сохраняет флаг, восстановление | T-22003, T-22013 | `test_archive_keeps_enabled_and_restore_returns_state`, `test_stand_reset_flow_after_group` | P15 |
| FR-1013 системное назначение без tasks.assign | T-22007 | `test_flow_assigns_member_without_tasks_assign`, `test_flow_assigns_different_unit_member`, `test_manual_assign_still_requires_tasks_assign` | P16 |
| NFR-774 атомарность и гонки | T-22008 | `test_two_creates_get_next_two`, `test_failed_create_does_not_advance_queue`, `test_single_candidate_concurrent_repeats_allowed`, `test_member_change_serializes_with_assignment`; `test_checklist_failure_rolls_back_task_and_cursor` | P17 |
| NFR-775 постоянный бюджет запросов | T-22006, T-22013 | `test_deadline_query_count_constant`, `test_assignment_query_count_constant`, `test_group_card_query_count_constant`, `test_group_list_query_count_constant` | P18 |
| NFR-776 права SPEC-009/021 | T-22007, T-22013 | `test_manual_assign_still_requires_tasks_assign`, `test_outsider_closed_group_hidden` | P19 |
| NFR-777 360 px и CSP | T-22014, T-22017 | `test_360_flow_section`, `test_task_form_flow_hint`, `test_every_portal_datefield_uses_portal_widget`; E2E `test_360_flow_section` | P20 |
| NFR-778 расписание без дублей | T-22011 | `test_archived_group_pauses_without_duplicate`, `test_two_ticks_one_schedule_with_flow_no_duplicate`, `test_manual_resume_after_flow_pause`; `test_template_run_with_checklist_vs_archive`, `test_template_run_vs_member_removal`, `test_template_run_vs_owner_transfer` | P21 |
| NFR-779 каталог и внешний текст | T-22016 | `test_notify_catalog.py`, `test_notify_catalog_2.py`, `test_notify_prefs.py`, `test_messenger_notify_2.py`, `test_tasks_notify.py`, `test_task_flow_notifications.py` | P22 |

## Браузерная приёмка

`backend/tests/e2e/test_t22_flows.py`, по 6 сценариев:

| Браузер | Результат | Каталог |
|---|---|---|
| Chromium | 6 passed | `crm-work/slice022/browser/chromium-20261202-101900/` |
| Firefox | 6 passed | `crm-work/slice022/browser/firefox-20261202-102140/` |
| Microsoft Edge | 6 passed | `crm-work/slice022/browser/edge-20261202-102439/` |
| Яндекс Браузер | 6 passed | `crm-work/slice022/browser/yandex-20261202-102703/` |

Сценарии: очередь и срок; ручной режим и резерв владельца; пустая
очередь и уведомление; задача из шаблона с группой; роли и архив;
карточка потока на 360 px.

## Полный серверный прогон

Первый прогон (`crm-work/slice022/full.log`): **5603 прошли, 2 упали,
3 сняты со сбора**, 1:04:48. Оба отказа — интеграционные недоработки
среза, а не дефекты алгоритма распределения:

- `test_audit_every_written_key_has_russian_label` — у новых записей
  журнала не было русских подписей (`fallback` и другие поля потока);
  подписи добавлены в `apps/tasks/audit_labels.py` и
  `apps/groups/audit_labels.py`.
- `test_notification_catalog_without_knowledge_has_no_knowledge_kinds` —
  устаревшее ожидание 53 вида без `knowledge`; каталог вырос до 54,
  счётчик обновлён.

Точечная проверка после исправлений: оба теста зелёные.

Второй прогон (`crm-work/slice022/full2.log`): **5604 прошли, 1 упал,
3 сняты со сбора**. Отказ — точный словарь подписей журнала задач
(`tests/test_tasks_audit.py`): в нём не было четырёх новых действий
`tasks.flow_*` и пяти полей потока. Словарь дополнен, точечный прогон
`test_tasks_audit.py` и `test_audit.py` — 8 passed.

Финальный прогон на итоговом HEAD (`crm-work/slice022/full3.log`):
**5605 прошли, 0 упали, 3 сняты со сбора**, 3 предупреждения (1:06:23).
Предупреждения — `PytestWarning` о пустом `match` в прежних тестах SLA,
к срезу не относятся.

## Нефункциональные проверки

- **NFR-774:** матрица гонок этапа 2 и отдельные гонки шаблона с архивом,
  исключением и передачей владения; отказ после выбора не расходует
  очередь; создание, курсор и задача — одна транзакция.
- **NFR-775:** тесты числа запросов списка, карточки, назначения и срока;
  календарь читается пакетно, без запроса на день; предел 5000 дней
  проверен на N=365 и неделе с одним рабочим днём.
- **NFR-776:** участник без `tasks.assign` получает назначение потоком,
  но не может назначить вручную; закрытая группа и уволенный участник
  закрыты; архив только для чтения.
- **NFR-777:** четыре браузера, 360 px, внешний CSS, портальный виджет
  даты; встроенных `<style>` нет.
- **NFR-778:** два тика одного расписания без дубля, пауза с причиной,
  ручное возобновление; savepoint откатывает задачу, чек-листы, курсор
  и запись запуска.
- **NFR-779:** каталог 57 видов, порядок задач 210–218; внешний текст
  без названия, описания и ФИО.

## Ограничения

- Стенд обновлён без сброса: применены миграции `groups 0002` и
  `tasks 0008`, образ пересобран. Синтетика 016–021 и записи браузерных
  прогонов 022 остаются; автоматического purge потоков нет.
- Известный дрейф `instructions.InstructionReminder.stage` существует
  с среза 010 и к 022 не относится; миграцию вне среза не создавали.
- В подписанных TASKS указан соседний путь
  `../crm-work/slice005/stage2/test.lock`; он существует и используется
  браузерным `run-t22.sh`. Скрипты этапов 2–5a запускались под
  `crm-work/slice020/test.lock` внутри репозитория. Это два разных файла,
  а не один замок; наложения прогонов в проверенных артефактах не
  обнаружено. Для следующих срезов путь и единый замок нужно согласовать.
- Низкие замечания ревью этапов не блокируют: имя OneToOne в плане,
  мёртвый параметр `flow_authorized`, лишние чтения `settings_for`,
  инлайновые Alpine-выражения, приём распределителя в режиме `queue`,
  повторная проверка группы при правке шаблона без явной группы.
  Отдельно: `test_explicit_deadline_preserved` этапа 2 был зелёным уже
  в RED (охранный тест, не падение), а параллельный tick этапа 3 добавлен
  после RED и вошёл в дополнительные ворота.
- Браузерный сценарий шаблона нажимает ручное создание задачи из шаблона
  с группой; плановый запуск расписания, уволенный сохранённый исполнитель
  и исключение соисполнителя проверены серверными тестами этапа 3, а не
  браузером.

## Непроверенные сочетания

Следующие сочетания подтверждены чтением кода и сервисными тестами,
но отдельного исполняемого сценария не имеют; они принимаются как
ограничение приёмки, а не как доказанное выполнение всех подпунктов:

- **P5:** HTTP-форма ручного создания при недоступных распределителе
  и владельце и плановый запуск с тем же исходом. Проверены сервисные
  `flow.apply` и `tasks.create` → `flow_no_assignee`, без HTTP-формы.
- **P8:** плановый запуск с недостижимым сроком и причиной
  `flow_deadline_unreachable` в истории расписания. Предел проверен
  сервисно.
- **P15:** создание задачи после восстановления группы: включённый поток
  снова распределяет, выключенный — нет. Проверены сохранение флага
  и текст карточки.
- **P17:** параллельное создание при резервном владельце (без кандидатов).
  Параллельные случаи двух и одного кандидата проверены.

Статически код `_run_one`/`tasks.create` обрабатывает эти исходы; дефекта
реализации ревью не установило. Владелец принимает приёмку с этими
ограничениями либо поручает добавить адресные тесты.
- Режимы «самостоятельно» и «по правилам автоматизации», аналитика
  эффективности и пороги нагрузки 10/5 не входят в срез по SPEC-022.

## Итог

Владелец принял срез 2026-12-02 с ограничениями; P5/P8/P15/P17
и низкие замечания этапов остаются в backlog.

Срез 022 реализован и проверен: серверные тесты, гонки, браузеры четырёх
семейств, журнал, уведомление и полный прогон. Приёмка обоснована
с ограничениями из разделов «Ограничения» и «Непроверенные сочетания»;
окончательное решение, подпись и `git push` остаются за владельцем.
