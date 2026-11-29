---
id: REV-CODE-018-3
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-018-stage3 sha256:f49823548e52840c149a6a5a5a319d919cc807ca2d38a5aa4b2395f1f52451fc
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 018, этап 3 (круг 2 — дельта)

Вердикт: **годен** (все три находки круга 1 закрыты).

Проверено закрытие В-находки и двух низких находок круга 1 по дельте `git diff 7ee9557`. Единый порядок
блокировок «шаблон → расписание» внесён в `_run_one` и закреплён SQL-тестом, denied-запись фиксируется по
`due`, cron-тест переименован. Новых расхождений нет. Тесты с БД не запускались (прогон оркестратора);
здесь — статическая сверка.

## Закрытие находок круга 1

| Находка | Статус | Где проверено |
|---|---|---|
| 1 (важная). Порядок блокировок «расписание → шаблон» в `_run_one` против «шаблон → расписание» у save/pause/resume/delete | **закрыто** | `_run_one` теперь читает `template_id` без блокировки (`values_list`, `template_runs.py:145–146`) и блокирует сперва шаблон (`select_for_update` :150), затем расписание (:151) — тот же порядок, что `_schedule_locked` (:47–48) и `delete_template`. AB–BA устранён |
| 2 (низкая). `_deny` писал `scheduled_at=planned` вместо `due` | **закрыто** | `_deny(…, due, "template_forbidden")` (:171) и `_deny(…, due, exc.code)` (:176); при `due is None` (`template_schedule_missing`, :168) остаётся `planned` — корректно, момента нет |
| 3 (низкая). Имя cron-теста не обновлено | **закрыто** | `test_cron_has_34_registers_and_four_tasks_jobs_under_is_installed`; docstring и `assert len(entries) == 34` согласованы (`test_tasks_deploy.py`) |

## Проверка новых изменений

- **Единый порядок блокировок.** Все пишущие пути теперь берут «шаблон → расписание»: `_run_one` (:150–151),
  `_schedule_locked` (:47–48), `delete_template` (шаблон `get_template(lock=True)`, затем `update` расписания).
  Чтение `template_id` без блокировки безопасно — `template_id` у OneToOne-расписания неизменяем после создания.
- **SQL-тест `test_locks_template_before_schedule`** (`test_task_template_runs.py:179–189`) перехватывает запросы
  `CaptureQueriesContext`, фильтрует `FOR UPDATE` и проверяет, что `tasks_tasktemplate` идёт раньше
  `tasks_tasktemplateschedule`. Строки таблиц не пересекаются как подстрока (`"tasks_tasktemplate"` с закрывающей
  кавычкой не входит в `"tasks_tasktemplateschedule"`), поэтому поиск различим. Импорт `CaptureQueriesContext` на
  месте (:8).
- **denied по `due`.** В двух ветках отказа запись `TaskTemplateRun` теперь фиксируется по фактическому моменту
  `due` (последний наступивший), а не по устаревшему `next_run_at`; случай «due отсутствует» корректно оставлен на `planned`.

## Прочие изменения в дельте (вне списка круга 2)

- `save_template` (в `templates.py`) дополнительно проверяет `assignee_dismissed` и `access.can_set_task(actor,
  assignee)` до сохранения. Это разумное дополнение к повторной проверке при плановом создании, но оно делает
  `save_from_task` строже, чем «проверка видимости» из PLAN-018: пользователь, видящий карточку, но не имеющий
  права назначения на её исполнителя, получит `assignee_forbidden`. На практике кнопка «Сохранить как шаблон»
  (этап 4) показывается только при `can_edit`, поэтому штатный путь не затрагивается; обработку нового кода
  ошибки во вьюхе `template_from_task` стоит проверить на этапе 4.
- В рабочем дереве уже присутствуют файлы этапа 4 (`views/template_pages.py`, `backend/templates/tasks/templates/`,
  `tests/test_task_template_views.py`, `tests/e2e/test_t18_task_templates.py`, `specs/018-task-templates/acceptance.md`)
  и правки `urls.py`/`views/depth.py`/`_card.html`/`page.html` — они вне рамок этапа 3 и здесь не проверялись.

## Ворота и механическая проверка

- Отпечаток получен командой `python3 tools/sdd.py отпечаток` по конкатенации `git diff 7ee9557` + текст четырёх
  файлов этапа 3 (`0005_task_template_schedules.py`, `services/template_runs.py`, `tests/test_task_template_runs.py`,
  `tests/test_task_template_races.py`): `sha256:f4982354…f52451fc` — значение во frontmatter.
- `python3 tools/sdd.py проверить`: 217 документов, 0 ошибок, 0 предупреждений.
- `python3 -m unittest discover -s tools -p "test_*.py"`: 176 тестов, OK.
- Запрещённых слов и секретов в проверяемых файлах нет. Коммитов и пуша нет.

## Что осталось за пределами проверки

- Тесты с БД (`test_task_template_runs`, `test_task_template_races`, регрессии) не запускались — их прогнал
  оркестратор под общей блокировкой; здесь — статическая сверка.
- Реальный deadlock в PostgreSQL не воспроизводился; SQL-тест подтверждает порядок блокировок статически.
- Интерфейс, e2e и нагрузка — этап 4; не выполнялись.

Путь отчёта: `docs/reviews/CODE-018-stage3.md`. Вердикт: **годен**. Открытых находок: высокая — 0, средняя — 0,
низкая — 0; всего 0.
