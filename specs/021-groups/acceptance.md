---
id: ACCEPT-021
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-021, PLAN-021, TASKS-021
исполнитель: DeepSeek Flash (оркестратор)
дата: 2026-12-01
---

# Приёмка среза 021: рабочие группы и проекты (CAP-49)

## Трассировка

| FR | Требование | Задача | Тест | Пункт |
|---|---|---|---|---|
| FR-979 | Создание группы/проекта, владелец | T-21001, T-21006, T-21012 | `test_create_owner_and_duplicate_title`, view/E2E | 1 |
| FR-980 | Уникальность названия | T-21001, T-21006 | `test_title_unique_case_insensitive_among_active` | 1 |
| FR-981 | Открытая/закрытая, краткая карточка | T-21005, T-21012 | `test_open_join_and_closed_direct_card`, `test_closed_direct_card_minimal` | 2 |
| FR-982 | Роли и права | T-21007, T-21012 | `test_moderator_rights_and_owner_protection`, `test_card_actions_by_role` | 3 |
| FR-983 | Передача владения | T-21006 | `test_transfer_owner_changes_roles` | 3 |
| FR-984 | Приглашения | T-21007 | `test_invite_accept_decline_and_duplicate`, `test_invite_accept_and_remove` | 4 |
| FR-985 | Заявки | T-21007 | `test_request_approve_reject_and_duplicate`, `test_request_approved` | 4 |
| FR-986 | Архив read-only | T-21006, T-21010 | `test_archive_and_restore_read_only`, `test_archived_read_only_full_service_matrix` | 6 |
| FR-987 | Удаление архивной без задач | T-21006 | `test_delete_only_archived_empty_group`, `test_soft_deleted_task_blocks_group_delete` | 6 |
| FR-988 | Задача в одной группе, права ссылки | T-21010 | `test_member_without_edit_cannot_change_group_link`, `test_editor_without_membership_cannot_choose_group` | 5 |
| FR-989 | Участники видят задачи | T-21010 | `test_member_sees_group_task_nonmember_not` | 5 |
| FR-990 | Фильтр/пресет/ссылка | T-21010, T-21013 | `test_group_filter_in_task_list`, `test_groups_preset_and_filter_for_member_only` | 5 |
| FR-991 | Права `groups.use/create` | T-21002 | `test_permissions_seeded_and_idempotent` | 1 |
| FR-992 | Уведомления 270–273 | T-21008 | `test_audit_no_request_text_and_notifications`, каталог | 4 |
| FR-993 | Журнал | T-21006, T-21008 | `test_audit_shape_and_cancel_request` | 7 |
| FR-994 | Список и поиск | T-21012 | `test_open_group_join_button_and_search` | 1 |
| FR-995 | Карточка группы | T-21012 | `test_card_actions_by_role_and_archive` | 3 |
| FR-996 | POST/CSRF | T-21012 | `test_archived_nonmember_action_is_404_and_csrf` | 7 |
| FR-997 | `tasks.use` и групповая видимость | T-21010 | `test_groups_use_and_tasks_use_are_separate` | 5 |
| NFR-768 | Нет утечек закрытой группы | T-21005 | `test_closed_direct_card_minimal`, E2E | 2 |
| NFR-769 | Список без N+1 | T-21012 | `test_group_task_query_count_constant` | 6 |
| NFR-770 | Задачи без обхода SPEC-009 | T-21010 | `test_groups_use_and_tasks_use_are_separate`, `test_removed_member...` | 5 |
| NFR-771 | Атомарность/гонки | T-21006, T-21007 | `test_groups_races.py` (8) | 3, 6 |
| NFR-772 | 360 px, виджет даты | T-21013 | `test_360_and_date_widget`, E2E | 8 |
| NFR-773 | Оргструктура не меняется | T-21001 | модели групп не связаны с `Unit` | 3 |

## Браузеры

`backend/tests/e2e/test_t21_groups.py`, по 4 сценария:

| Браузер | Результат | Каталог |
|---|---|---|
| Chromium | 4 passed | `crm-work/slice021/browser/chromium-20261202-014413/` |
| Firefox | 4 passed | `crm-work/slice021/browser/firefox-20261202-014606/` |
| Microsoft Edge | 4 passed | `crm-work/slice021/browser/edge-20261202-014820/` |
| Яндекс Браузер | 4 passed | `crm-work/slice021/browser/yandex-20261202-015010/` |

## Полный прогон

`crm-work/slice021/full4.log` — **5522 прошли, 0 упали, 3 сняты со сбора**,
3 предупреждения (1:08:47), на итоговом коде после исправлений старых
тестов под новое приложение, права и меню.

## Ограничения

- HTTP read-only-матрица этапа 3 закрыта не полностью (P2 ревью).
- Стенд не сбрасывался; синтетика 016–021 остаётся.
- Автоматического purge групп нет.
