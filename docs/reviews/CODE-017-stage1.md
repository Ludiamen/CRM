---
id: REV-CODE-017-1
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-017-stage1 sha256:80fb41254dccd972e8b3951eb2ec9bd3c90755ee74d20f3c9ff67481a207d3c2
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 017, этап 1

Вердикт: «годен» (открытых низких находок — 2).

Модель-ревьюер — `deepseek/deepseek-v4-pro`. Проверены изменения этапа 1 (T-17001, T-17002) поверх базы
`a9bced5` (HEAD). Отпечаток в `проверяет` — sha256 конкатенации `git diff a9bced5` по трём изменённым файлам
плюс полный текст двух новых файлов (`0003_task_depth.py`, `test_tasks_depth_models.py`). Тесты с БД не
запускались: их под общей блокировкой прогнал оркестратор. Код и документы не менялись; записан только этот отчёт.

## Состав изменений

| Файл | Статус | Содержание |
|---|---|---|
| `backend/apps/tasks/models.py` | изменён | `Task.parent` (self-FK, `SET_NULL`, `subtasks`), `TaskChecklist`, `TaskChecklistItem` |
| `backend/apps/tasks/migrations/0003_task_depth.py` | новый | миграция после `0002_ticket_number` |
| `backend/apps/tasks/stand.py` | изменён | `TABLES` и порядок удаления: чек-листы и пункты до `Task` |
| `backend/tests/test_tasks_stand.py` | изменён | проверка сброса списков и пунктов |
| `backend/tests/test_tasks_depth_models.py` | новый | `test_old_task_without_parent`, `test_deleting_checklist_cascades_items`, `test_purging_parent_keeps_child` |

## Проверено и верно

- **Миграция.** `0003_task_depth` зависит от `('tasks', '0002_ticket_number')` (:9–11), что соответствует
  T-17001 «после `0002_ticket_number`». `Task.parent` — nullable self-FK `SET_NULL` с `related_name='subtasks'`
  (:14–18); старым задачам родитель не заполняется (нет `RunPython`, только `AddField` с `null=True`).
  `TaskChecklist`/`TaskChecklistItem` — `title` до 300, каскад от задачи и списка, `ordering=('pk',)` у пунктов,
  `default_permissions=()` (:19–42).
- **Миграция ↔ модели.** Поля совпадают один в один: `parent` (self-FK, `SET_NULL`, `blank=True, null=True`,
  `subtasks`), `TaskChecklist.task`/`TaskChecklistItem.checklist` (CASCADE, `checklists`/`items`), `done`
  (`BooleanField`, default `False`), `Meta.ordering=("pk",)` и `default_permissions=()` у обоих новых классов.
  Автоиндексы по внешним ключам создаются по умолчанию (`db_index=True`) — обратный запрос `subtasks` и
  «дети списка» индексированы.
- **Обычная физическая очистка.** `retention.py` не потребовал правки: `purge` удаляет `Task` через
  `Task.objects.filter(pk__in=ids).delete()`, Django-коллектор применяет `CASCADE` к спискам и пунктам и
  `SET_NULL` к `parent` дочерних задач. Это закреплено `test_purging_parent_keeps_child`
  (`backend/tests/test_tasks_depth_models.py:32–46`): `purge` удаляет 1 родителя, ребёнок остаётся с
  `parent_id=None`, список и пункт родителя исчезают.
- **Сброс.** `stand.py`: `TABLES` дополнен `tasks_taskchecklistitem`, `tasks_taskchecklist` перед таблицами
  задач (:25–36), а цикл удаления — `TaskChecklistItem`, `TaskChecklist` перед `Task` (:74–77); зависимые
  стираются раньше. Порядок верен, сирот не остаётся.
- **Тесты моделей.** `test_old_task_without_parent` (:11–14) — у свежей задачи `parent_id is None`;
  `test_deleting_checklist_cascades_items` (:17–29) — удаление списка каскадно удаляет пункт и не меняет
  `status` задачи; `test_purging_parent_keeps_child` (:32–46) — штатная очистка по сроку. `make_task(...)`
  принимает `**extra`, поэтому `make_task(parent=...)` и `make_task(deleted_at=...)` корректно доходят до
  `Task.objects.create(...)`.
- **Тест сброса.** В `test_tasks_stand.py` добавлены создание списка и пункта через соединение `migrate` и
  проверка их удаления после `stand_reset` (:148–163). Секретов и реальных ПДн нет, данные синтетические.
- **Регрессия.** Модули ворот T-17003 (`test_tasks_depth_models`, `test_tasks_models`, `test_tasks_retention`,
  `test_tasks_stand`) существуют; прогон под блокировкой выполнил оркестратор.

## Находки

| № | тяжесть | что не так | где (файл:строка) | почему важно | что исправить |
|---|---|---|---|---|---|
| 1 | низкая | Локальный кортеж `TABLES` в тесте сброса не расширен новыми моделями, а создание списка/пункта вставлено только в один тест, а не в `_stand_data`. Покрытие полное за счёт отдельных `assert not _on(...).exists()`, но помощник `_counts()` остаётся неполным относительно модели, и остальные тесты сброса не упражняют чек-листы. | `backend/tests/test_tasks_stand.py:25–26, 148–163` | Будущий тест, добавивший чек-листы через `_stand_data` и положившийся на `_counts()`, пропустит их; расхождение списка таблиц с моделями сбивает с толку. | Добавить `TaskChecklist`, `TaskChecklistItem` в локальный `TABLES` и/или создавать их в `_stand_data`, чтобы все тесты сброса покрывали очистку списков и пунктов. |
| 2 | низкая | Докстринг `retention.purge` по-прежнему перечисляет только «комментарии и строки файлов» как удаляемые вместе с задачей, не упоминая списки и пункты, которые теперь удаляются каскадом. | `backend/apps/tasks/services/retention.py:3–4` | Поведение верно (каскад), но описание не отражает новые зависимости; следующий читатель может не увидеть, что чек-листы чистятся вместе с задачей. | Уточнить докстринг: вместе с задачей каскадом удаляются списки, пункты, комментарии и строки файлов. |

## Что не проверялось

- Тесты с БД (`test_tasks_depth_models`, `test_tasks_models`, `test_tasks_retention`, `test_tasks_stand`) не
  запускались — их прогнал оркестратор под общей блокировкой; здесь выполнена только статическая сверка.
- `makemigrations --check` не выполнялся (сверка миграции с моделями — ручная, поле за полем).
- Браузерный проход, e2e, нагрузка и SQL-бюджеты — этапы 2–4; не выполнялись.
- Откат миграции на копии базы и проверка существующих данных срезов 001–016 не выполнялись.

Путь отчёта: `docs/reviews/CODE-017-stage1.md`. Вердикт: **годен**. Открытых находок: высокая — 0,
средняя — 0, низкая — 2; всего 2.
