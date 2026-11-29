---
id: TASKS-017
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-017
основан_на: PLAN-017 sha256:f91aba510a78fd046535937b50a4e15273840ff92a3641d324d59f0c130adef0
подпись: Максим | 2026-11-29T20:09+03:00 | sha256:949388410338031fb6bd3e1db14f93aa604474ca22ec6ce96c8b0335e368c494
---

# Задачи среза 017: чек-листы и подзадачи

## Правила выполнения

Этапы последовательны, общий файл правит один исполнитель. В каждой задаче
сначала добавить тесты и зафиксировать ожидаемый RED там, где проверяется
новое поведение; затем реализация и GREEN. До следующего этапа — целевой
регресс, независимое ревью другим семейством, устранение находок, коммит.
Для тестов использовать `tests.support_tasks` и существующие портальные
фикстуры; в логах и отчётах секреты только `***`, данные синтетические.

Команда целевого прогона из корня: `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test <пути тестов относительно backend/> -q`.
Прогоны на одной БД только под общей блокировкой; длительные прогоны через
`systemd-run --user` с файлами статуса, лога и кода выхода. Сброс стенда
только по разрешению владельца.

## Этап 1. Хранение и очистка

- [x] T-17001 [code] Добавить nullable `Task.parent` (`SET_NULL`, обратная связь `subtasks`), `TaskChecklist` и `TaskChecklistItem`, миграцию после `0002_ticket_number`; не заполнять родителя старым задачам. `backend/tests/test_tasks_depth_models.py`: `test_old_task_without_parent`, `test_deleting_checklist_cascades_items` — (FR-948 / FR-951 / FR-952).
- [x] T-17002 [code] Проверить ветку физической очистки в `services/retention.py`, дополнить `stand.py` и `backend/tests/test_tasks_stand.py` для списков и пунктов. В `test_tasks_depth_models.py::test_purging_parent_keeps_child` проверить именно штатную очистку: ребёнок остаётся, `parent_id` очищается, данные списков родителя удалены — (FR-948 / FR-951 / FR-952).
- [x] T-17003 [arch] Ворота: `tests/test_tasks_depth_models.py tests/test_tasks_models.py tests/test_tasks_retention.py tests/test_tasks_stand.py`; проверка миграций приложения `tasks`, независимое ревью и коммит — (FR-948 / FR-951 / FR-952).

## Этап 2. Сервисы чек-листов

- [x] T-17004 [code] Реализовать операции списков и пунктов из PLAN-017 в `services/checklists.py`: обязательное название до 300 символов, каскадное удаление пунктов и порядок добавления; повторная проверка права редактирования и принадлежности записей после блокировки задачи. `backend/tests/test_tasks_checklists.py`: `test_checklist_title_validation`, `test_flat_items_in_insertion_order`, `test_item_wrong_task_is_hidden` — (FR-948 / NFR-760).
- [x] T-17005 [code] Добавить явное `set_item_done`, право редактора или текущего исполнителя; синхронизировать перечитывание и блокировку в изменении и удалении задачи. Зарегистрировать семь событий чек-листа по PLAN-017 в `audit_labels.py`; дубли отметок не пишут аудит. В том же модуле тестов: `test_checklist_permissions_and_assignment_change` (включая отказ соисполнителю и наблюдателю без права правки), `test_duplicate_mark_audits_once`, `test_mark_all_keeps_task_status`, `test_delete_and_mark_cannot_restore_item` (отдельные соединения PostgreSQL, оба порядка операций) — (FR-948 / FR-949 / FR-952 / NFR-760).
- [x] T-17006 [arch] Ворота: `tests/test_tasks_checklists.py tests/test_tasks_edit.py tests/test_tasks_permissions.py tests/test_tasks_audit.py`; независимое ревью и коммит — (FR-948 / FR-949 / FR-952 / NFR-760).

## Этап 3. Подзадачи и видимость

- [x] T-17007 [code] Добавить `create_subtask` в `services/tasks.py`: блокировка родителя до проверки права редактирования, обычное назначение через `create`, сохранение связи и служебного аудита `tasks.subtask_linked` с типом `tasks.subtask_link` в одной транзакции. Не включать родителя в обычную историю, событие создания или уведомления. `backend/tests/test_tasks_subtasks.py`: `test_observer_cannot_create_even_for_self`, `test_assignment_rules_apply`, `test_child_can_be_parent`, `test_statuses_independent`, `test_parent_deleted_before_create_is_rejected`, `test_create_and_delete_lock_parent`, `test_create_side_effects_do_not_expose_parent`, `test_relation_audit_persists_outside_task_feed` — (FR-950 / FR-951 / FR-952 / NFR-760).
- [x] T-17008 [code] Реализовать пакетную выборку доступных прямых связей `visible_relations` в `services/card.py`; проверять каждую сторону по обычным правам, не представлять скрытые связи счётчиками. В том же модуле тестов: `test_relations_filter_both_directions`, `test_relations_query_count_does_not_grow_with_children` — (FR-951).
- [x] T-17009 [arch] Ворота: `tests/test_tasks_subtasks.py tests/test_tasks_visibility.py tests/test_tasks_create.py tests/test_sd_012_tasks.py tests/test_calendar_meeting_tasks.py`; независимое ревью и коммит — (FR-950 / FR-951 / FR-952 / NFR-760).

## Этап 4. Карточка и приёмка

- [ ] T-17010 [code] Подключить разделы чек-листов и подзадач на полной странице и HTMX, форму создания с родительским URL и POST с CSRF; без вложенных форм. Файлы: `urls.py`, `views/depth.py`, `views/pages.py`, шаблоны `backend/templates/tasks/`. `backend/tests/test_tasks_depth_views.py`: `test_hidden_links_absent_from_html`, `test_relation_audit_not_in_either_card`, `test_direct_post_cannot_bypass_rights`, `test_plain_and_htmx_card`, `test_legacy_list_card_boards` — (FR-948 / FR-949 / FR-950 / FR-951 / FR-952 / NFR-760).
- [ ] T-17011 [code] Добавить `backend/tests/e2e/test_t17_task_depth.py`: `test_checklists_and_roles`, `test_subtask_assignment_visibility_and_statuses`, `test_deleted_parent_keeps_child_and_audit`; проверить клавиатурную навигацию в форме — (FR-948 / FR-949 / FR-950 / FR-951 / FR-952).
- [ ] T-17012 [arch] Ворота: `tests/test_tasks_depth_views.py`, затем полный серверный прогон и проверка миграций; Playwright на стенде по трём сценариям T-17011. В отчёте сохранить команды, версии браузеров, идентификаторы прогонов, результаты и ограничения. Сверить `tools/sdd.py проверить` и `python3 -m unittest discover -s tools -p "test_*.py"`; независимое ревью этапа и коммит — (FR-948 / FR-949 / FR-950 / FR-951 / FR-952 / NFR-760).
