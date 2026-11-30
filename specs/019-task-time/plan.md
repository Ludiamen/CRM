---
id: PLAN-019
вид: план
статус: черновик
версия: 1
зависит_от: SPEC-019, CONST
основан_на: SPEC-019 sha256:a12523ac0a047e48726b0112192389741853cb52930cd0c63d6ca60c35f1f292
---

# План среза 019: учёт времени и плановые трудозатраты

**Цель:** реализовать CAP-101 по SPEC-019 в `apps.tasks`.

**Архитектура:** записи времени — отдельная модель с внешним ключом на задачу
и сотрудника. Активный таймер — запись без конца; уникальность слота держит
частичный уникальный индекс PostgreSQL, а операции человека сериализуются
блокировкой строки сотрудника. План и признак учёта — поля задачи; карточка
и список читают агрегат из записей.

**Стек:** Django, PostgreSQL, Django templates + HTMX, Playwright.
Новых зависимостей нет.

## Общий контракт

- Доступ к задаче — `tasks.access.visible`, правка плана и признака —
  `can_edit_fields`. Чужая задача и скрытая запись — 404. Все мутации POST
  с CSRF; сервер повторяет проверку прав под блокировкой.
- Заметка хранится как данные, экранируется шаблоном, не пишется в журнал,
  события шины, ленту и диагностику. В журнал идут идентификаторы, минуты,
  способ, было/стало для минут, плана и признака.
- Идущий интервал не входит в факт; факт — сумма сохранённых записей.
- Старые задачи получают план NULL и признак «включён» миграцией данных
  без изменения статусов, сроков и прав.
- Этапы последовательны: тесты RED → реализация → GREEN → независимое
  ревью → коммит. Общие прогоны БД — под действующей блокировкой; долгие —
  через `systemd-run --user` со статусом, логом и кодом выхода.

## 1. Хранение и ограничения — FR-960…965, NFR-763

- `backend/apps/tasks/models.py`, миграция после `0005`:
  `Task.planned_minutes` (PositiveIntegerField, null), `Task.tracking_enabled`
  (BooleanField, default True). `TimeEntry(task, user, source timer|manual,
  work_date, minutes, note, started_at, ended_at)`; `ended_at IS NULL` —
  активный таймер, `minutes` заполняется при закрытии. Индексы:
  `(task, work_date)`, `(user, ended_at)`. Частичный уникальный индекс
  `(user) WHERE ended_at IS NULL` именем ≤30 знаков. Проверки БД:
  `minutes BETWEEN 1 AND 1440` для закрытых записей, `planned_minutes`
  `NULL OR BETWEEN 0 AND 60000`, заметка ≤500.
- Миграция данных: `tracking_enabled=True` для существующих задач, план NULL;
  отдельного заполнения не требуется, значение по умолчанию задаёт поле.
- Очистка: записи удаляются вместе с задачей окончательной уборкой
  (`services/retention.py`) и при сбросе стенда (`stand.py`), до задачи.
- RED → GREEN: `tests/test_task_time_models.py` —
  `test_partial_unique_one_active_timer`, `test_minutes_and_note_constraints`,
  `test_plan_bounds_and_default_enabled`, `test_task_purge_removes_entries`,
  `test_stand_reset_removes_entries`.
- Ворота этапа: модели, retention, stand; сухая проверка миграций.

## 2. Сервис записей и таймера — FR-960…963, FR-967, NFR-763

- `services/time_entries.py`: `visible_entries(actor, task)`, `summary(actor,
  task)` (план, факт, остаток, превышение, скрытие при выключенном признаке),
  `add_manual(actor, task_id, *, work_date, minutes, note="")`,
  `start_timer(actor, task_id)`, `stop_timer(actor)`, `update_entry(actor,
  entry_id, *, minutes=None, note=None)`, `delete_entry(actor, entry_id)`.
- `start_timer`: `select_for_update` строки сотрудника; перечитать активную
  запись; при ней — закрыть фактическими минутами (вниз до целых, <1 минуты
  не создавать) и создать новую; повторный старт того же таймера — no-op без
  аудита; возвращает состояние и признак переключения. `stop_timer`
  идемпотентен. Обе операции — одна транзакция с аудитом.
- `update_entry`: только своя запись; ручная — 7 календарных дней
  от `work_date` включительно, минуты 1…1440, дата не меняется; таймерная —
  только заметка. Удаление таймерной запрещено. Повторно проверить
  `visible` и владение.
- `add_manual`: своя запись, дата не в будущем по Москве, 1…1440 минут,
  признак учёта включён, задача видима и не удалена.
- `services/tasks.py`: при переводе в «Готово», мягком удалении и исключении
  участника закрывать его активный таймер по этой задаче. Вызов — внутри
  существующих транзакций, без изменения их контракта.
- `set_plan(actor, task, minutes)` и `set_tracking(actor, task, enabled)`:
  права полей, границы, аудит было/стало; выключение останавливает все
  активные таймеры этой задачи и пишет журнал в одной транзакции.
- RED → GREEN: `tests/test_task_time_service.py` —
  `test_start_switches_and_closes_with_minutes` (23:58→00:07 = 9, дата старта),
  `test_short_timer_creates_nothing`, `test_repeat_start_noop_and_no_audit`,
  `test_repeat_stop_idempotent`, `test_manual_date_and_limits`,
  `test_seven_day_edit_window_and_note_only`, `test_force_stop_on_done_delete_member`,
  `test_visibility_after_access_loss_and_delete`, `test_plan_and_toggle_audit`,
  `test_toggle_off_stops_all_task_timers_only`, `test_note_never_in_audit`.
- Ворота: сервисные тесты и регрессии комментариев, удаления, срока хранения.

## 3. Конкуренция и агрегаты — NFR-763, FR-964…967

- Гонки на реальных соединениях PostgreSQL: `tests/test_task_time_races.py` —
  два параллельных старта одного сотрудника дают один таймер и один отказ
  или переключение по порядку блокировки; конкурирующие стоп и старт
  не создают двойного закрытия; ручная запись одновременно с удалением
  задачи фиксируется или отклоняется целиком; выключение признака
  одновременно со стартом не оставляет активного таймера.
- Агрегат: факт и остаток считаются одним запросом с `COALESCE`; список
  задач получает признак превышения пакетно, без запроса на строку.
  `tests/test_task_time_aggregate.py` — `test_summary_math_and_zero_plan`,
  `test_list_overrun_query_count_does_not_grow`, `test_running_interval_excluded`.
- Ворота: гонки, агрегаты, регрессия списка и карточки; независимое ревью.

## 4. Интерфейс и приёмка — FR-960…968

- `urls.py`, `views/time_entries.py`, `templates/tasks/_time.html`:
  раздел карточки «Учёт времени» с таймером, ручной формой, списком записей
  (дата, автор, минуты, заметка), итогом и остатком; форма плана и
  переключатель для редактора; подсветка превышения в карточке и списке.
  Заметка выводится экранированно, без поиска. Скрытая запись — 404.
- RED → GREEN: `tests/test_task_time_views.py` —
  `test_foreign_and_hidden_entry_404`, `test_timer_and_manual_forms`,
  `test_plan_and_toggle_only_for_editors`, `test_list_overrun_marker`,
  `test_note_is_escaped`.
- Playwright `tests/e2e/test_t19_task_time.py`: переключение таймера между
  задачами с предупреждением; ручная запись и границы плана; скрытие факта
  при выключении и возврат; таймер на другой задаче продолжает идти.
- Ворота: целевые модули, полный прогон, браузеры, отчёт приёмки.
