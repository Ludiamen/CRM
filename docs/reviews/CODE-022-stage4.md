---
id: REV-CODE-022-STAGE4
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-022-STAGE4; HEAD d914b6b3ccae3754178ff1c60c1684cecfd9ef87; файлы backend/apps/groups/services/flow.py, backend/apps/groups/views.py, backend/apps/groups/urls.py, backend/templates/groups/card.html, backend/templates/groups/_flow.html, backend/static/groups/groups.css, backend/apps/tasks/views/actions.py, backend/apps/tasks/views/pages.py, backend/templates/tasks/new.html, backend/templates/tasks/_assignee.html, backend/templates/tasks/_card.html, backend/apps/tasks/services/tasks.py, backend/tests/test_task_flow_views.py
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-12-02
---

# Независимое ревью этапа 4 среза 022 (T-22013…T-22015)

## Вердикт

**Этап годен.** Блокирующих и важных замечаний нет; две находки низкой
важности (R22-1…R22-2). Проверены незакоммиченные изменения рабочего дерева
поверх HEAD `d914b6b`, а не только сами файлы: POST-форма потока и права,
защита от устаревшей формы, журнал действий и распределения, подсказка
исполнителя при создании и ручная смена на карточке, разграничение
создания/правки, постоянство запросов списка и карточки, внешние стили.
Сверено с подписанными SPEC-022 (FR-1004, FR-1008, FR-1009, FR-1011, NFR-775,
NFR-777), PLAN-022, TASKS-022 (этап 4), CONST и `docs/sdd-process.md`.

RED подтверждён как падение именно ожидаемого поведения (нет URL потока,
нет раздела карточки, нет журнала распределения, нет подсказки и поля
исполнителя), GREEN — независимый прогон заданной выборки **56 passed**;
регрессия трёх файлов — **39 passed**; `makemigrations --check` чист. В тестах
нет `skip`/`xfail`; все 14 точных имён T-22013/T-22014 присутствуют,
параметризация архива даёт 15 собранных случаев.

Вердикт относится к объёму этапа 4 (интерфейс и права). Уведомления,
браузерный проход 360 px в четырёх браузерах и приёмка — этап 5, здесь не
проверялись.

## Что проверялось и подтверждено по первичным данным

1. **FR-1008 (права раздела «Поток»).** `group_flow` — `@require_POST` +
   `groups.use`, затем `_group_or_404` и `access.can_view` (`views.py:130–135`):
   чужой закрытой группе POST отвечает 404, карточка постороннему — краткая
   SPEC-021 (раздел `{% include "groups/_flow.html" %}` в ветке `{% else %}`
   полной карточки, `card.html:36–49`), поток и очередь скрыты. Кнопки формы —
   только `{% if can_manage and not group.archived_at %}` (`_flow.html:22`),
   участник без роли видит раздел без `data-flow-form`. Архив — чтение и
   `group_archived` на POST (`validate`/`disable` → `_require_active`).
   Подтверждено `test_owner_and_moderator_save_flow`, `test_member_read_only`,
   `test_outsider_closed_group_hidden`, `test_archived_group_read_only`,
   `test_flow_section_renders_for_roles`.

2. **FR-1009 (CSRF, stale, идемпотентность).** `flow.save`/`disable` принимают
   `expected_updated_at`; `_check_version` сверяет его с `row.updated_at` под
   `select_for_update` строки потока, до записи (`flow.py:80–90,98–99,126`);
   `None` — внутренние вызовы, пустая строка — отсутствие потока. Несовпадение
   — `flow_stale` без записи; скрытое поле формы отдаёт `{{ flow.updated_at|date:'c' }}`
   (`_flow.html:26`), `parse_datetime` и сравнение aware-дататаймов корректно
   переносят смещение Europe/Moscow. Повтор тех же значений — `before == after`
   → возврат без журнала (`flow.py:103–104`); повторное выключение — без дубля.
   CSRF — middleware до view; `test_csrf_and_stale_form_change_nothing` фиксирует
   403 и `test_repeat_save_no_duplicate_audit` — отсутствие дублей.

3. **FR-1011 (журнал).** Действия потока пишутся как
   `tasks.flow_enabled|flow_updated|flow_disabled` с `before/after` состояния,
   без текста задач (`flow.py:110–114,132–133`). Назначение потоком — отдельное
   `tasks.flow_distributed` (`tasks.py:165–168`) с `group`, `mode`,
   `assignee` (pk), `fallback`; оно не дублирует `tasks.created` и не содержит
   названий/описаний. `test_flow_audit_records_actions_without_task_text`
   проверяет состав действий, порядок `fallback` `[False, True]`, отсутствие
   текста задачи и ровно один `tasks.created`.

4. **Разграничение создания и правки.** Подсказка «Исполнителя назначит поток»
   — только на `/tasks/new/`: `flow_hint` (`actions.py:77–89`) проверяет
   доступную группу членства (`_workgroups` + `members__user=user`,
   `archived_at__isnull=True`) и `settings_for(...)["flow"].enabled`, т.е.
   IDOR-подсказки нет, сервер создания проверяет поток заново. Фрагмент HTMX
   отдаётся тем же `/tasks/new/` при `HX-Target == "task-assignee"` и
   `is_fragment` (`pages.py:155–156`) — без нового URL; HTMX шлёт
   `HX-Target` как `id` цели без `#` (htmx-2.0.11 `"HX-Target":f(t,"id")`),
   сравнение корректно. Карточка существующей задачи сохраняет поле
   исполнителя (`_card.html:60–65`, `card_context` отдаёт `people`);
   `service.update` по-прежнему проверяет `_allowed_assignee` (SPEC-009) и не
   трогает `last_assignee`. Форма без группы идёт прежним путём.
   `test_task_form_flow_hint`, `test_existing_task_assignee_change_keeps_queue`.

5. **NFR-775 (без N+1).** `settings_for` заранее `select_related`
   `manual_distributor`/`last_assignee` (`flow.py:41`); очередь — один запрос.
   `_card_context` считает `flow_settings` и `flow_distributors` только при
   `full`. `test_group_card_query_count_constant`,
   `test_group_list_query_count_constant` фиксируют постоянное число запросов
   на малом и большом наполнении.

6. **NFR-777 (внешний CSS, 360 px, виджет даты).** Новые стили — только
   `backend/static/groups/groups.css`, подключён в `_assets.html` для
   `/groups/`; `_flow.html` без `<style>`, `test_360_flow_section` проверяет
   `class="group-flow` и отсутствие `<style` в теле. Дат в форме потока нет
   (план это явно фиксирует); `test_date_field.py` — охранный прогон
   портального виджета даты задачи.

7. **Безопасность.** Подмена недоступной группы — 404 (`can_view`/`_group_or_404`);
   IDOR распределителя — `validate` через `active_member` (действующее членство);
   права — `can_manage_members` в `validate` и `disable`. XSS: `flow_posted.mode`
   в `x-data` экранирован `escapejs` (проверено в Django 5.2.17 — `<`, `>`, `&`,
   кавычки → `\uXXXX`), прочие значения — автоэкранирование. CSP без
   `unsafe-inline`/`unsafe-eval`; Alpine — CSP-сборка 3.17.4 со встроенным
   парсером выражений (без `eval`/`new Function`).

## Находки

### R22-1 — низкая: инлайновые выражения Alpine в разделе потока

- **Факт.** `_flow.html` использует инлайновые выражения
  `x-data="{ mode: '…' }"`, `x-show`, `x-bind:disabled` (`_flow.html:24,37,38`),
  тогда как соглашение проекта (комментарии `shell.js`, `admin.js`: «в
  выражениях страниц — только имена свойств и методов; вся логика здесь»)
  предписывает регистрацию через `Alpine.data()`. CSP-сборка 3.17.4 вычисляет
  их встроенным парсером без `eval`, поэтому заголовок CSP не нарушается и
  функционально переключатель режима работает; но в этапе 4 поведение
  проверено только серверной разметкой, а видимость/блокировка поля
  распределителя при смене режима и отсутствие «мигания» до инициализации
  Alpine (`x-cloak` не применяется) — вопрос браузера.
- **Доказательство.** `backend/templates/groups/_flow.html:24,37,38` против
  `backend/static/js/shell.js:2` и `backend/static/js/admin.js:2`;
  `test_360_flow_section` проверяет лишь `class="group-flow` и отсутствие
  `<style>`, не поведение директив.
- **Требуемое исправление.** Не блокирует. Подтверждается браузерным проходом
  этапа 5 (`test_t22_flows.py::test_flow_settings_roles_and_archive`,
  `test_360_flow_section`). При желании — вынести логику в `Alpine.data()` по
  образцу `shell.js` и добавить `x-cloak` для поля распределителя.

### R22-2 — низкая: распределитель принимается и в режиме «очередь»

- **Факт.** `validate` разрешает непустого действующего распределителя в
  режиме `queue`: условие отказа срабатывает только при
  `distributor непустой и user is None` или `mode == manual и user is None`
  (`flow.py:70–71`). Поэтому подделанный POST `mode=queue&distributor=<id>`
  сохранит `manual_distributor` в очереди, хотя `assign_for_task` его
  игнорирует (`flow.py:143–145`) и карточка его не показывает
  (`{% if flow.mode == "manual" %}`). Штатная форма защищена только клиентским
  `x-bind:disabled`, который не работает без JS.
- **Доказательство.** `backend/apps/groups/services/flow.py:66–72,101–107`
  против `assign_for_task` (`flow.py:139–152`) и `_flow.html:8–9`.
- **Требуемое исправление.** Не блокирует. Влияние ограничено неиспользуемым
  полем; допустимо как «память» прошлого распределителя при переключении
  режима. При желании — обнулять `manual_distributor` при `mode == "queue"`
  в `save` либо отклонять `distributor` в очереди.

## Проверки инструментами

- Основная выборка этапа 4 (независимый прогон под общей блокировкой):
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_flow_views.py tests/test_groups_views.py tests/test_date_field.py tests/test_tasks_list.py tests/test_permissions.py -q'`
  → **56 passed in 94.25s**.
- Регрессия (независимый прогон под общей блокировкой):
  `flock crm-work/slice020/test.lock -c 'docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests/test_task_flow_service.py tests/test_tasks_edit.py tests/test_tasks_card_section.py -q'`
  → **39 passed in 68.67s**.
- Миграции:
  `docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T --entrypoint /opt/venv/bin/python test manage.py makemigrations groups tasks --check --dry-run`
  → **No changes detected in apps 'groups', 'tasks'**.
- Артефакты исполнителя: `red.log` (`12 failed, 44 passed` — ожидаемые падения
  нового URL/раздела/журнала/подсказки; охранные проверки скрытия закрытой
  группы и постоянства запросов уже зелёные), `green.log` (`56 passed`),
  `checks.log` (`33 passed`), `migrations.log`, `sdd.log`
  (`264 документа, 0 ошибок, 0 предупреждений`), `tools-tests.log` (`176 OK`),
  `secrets.log` (чисто).
- `git diff --check` чист; подписанные документы SPEC-022/PLAN-022/TASKS-022,
  CONST и `docs/sdd-process.md` не изменены; миграций нет. В новых тестах нет
  `skip`/`xfail`; точные имена тестов T-22013…T-22014 присутствуют полностью,
  параметризация архива — легитимна.
