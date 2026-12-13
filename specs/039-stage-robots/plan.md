---
id: PLAN-039
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-039, ADR-0039, ADR-0022, ADR-0018, SPEC-009, SPEC-013, CONST, TGT-ARCH, TGT-NFR
основан_на: SPEC-039 sha256:46e0004a84c11ad5084c7bc322388bc596a66a64344f25b6c96d51013290344d
подпись: Максим | 2026-12-13T20:15+03:00 | sha256:02aa1e6baabd1a2c21bfb6623aed36b14f9e399fb5ac1f889a09e5dd063d2390
---

# План среза 039: робот стадии задач, предел действий, очистка журнала

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | Робот живёт в `apps.automation`; `tasks` только публикует событие; автоматизация не импортирует `tasks` напрямую | нет |
| настройка-без-кода | Стадия, действия, задержка и приоритет — данные; новых схем стадий нет | нет |
| права и минимум доступа | Нового права нет; глобальные роботы — `automation.manage`, роботы автора — администратор и автор задачи (`tasks.use`); робот не расширяет доступ | нет |
| аудит-изменений | Изменения робота — `audit.record`; запуски — дописываемые строки; системные записи с пустым автором | нет |
| пдн-152фз | Закрытый набор подстановок FR-817; в журнал и уведомления не попадают название, описание и комментарии задачи, ФИО и адрес | нет |
| секреты-в-коде | Новых секретов нет; внешних вызовов нет | нет |
| sql-только-параметры | ORM; условий у робота нет — стадия проверяется сравнением кода статуса | нет |
| стек | Django 5.2, PostgreSQL 17, RQ; новых пакетов нет | нет |
| тест-на-требование | Каждый FR-1251…1267 и NFR-889…894 закрыт тестом, замером или артефактом (раздел «Проверка») | нет |
| один автор на файл | Общие файлы закреплены за задачами (см. «Порядок этапов») | нет |

## Технический контекст

- Приложение `automation` (срез 013): `Rule`, `RuleAction`, `RuleRun`,
  `RuleActionRun` (`backend/apps/automation/models.py:16-166`), запуск правил
  (`services/rules.py:21-100`), цепочка (`services/chain.py:10-70`), действия
  (`services/actions/__init__.py:24-77`), отложенные (`services/tick.py:28-75`),
  доступ (`services/access.py:13-51`), форма и страницы
  (`forms.py`, `views.py`, `templates/automation/`).
- Событие задачи уже публикуется с `before`/`after` и `event_id`
  (`backend/apps/tasks/services/events.py:27-29`,
  `backend/apps/tasks/services/tasks.py:395`); значения субъекта читаются после
  перехода (`backend/apps/tasks/automation.py:56-72`).
- Подписка на шину — `backend/apps/automation/subscriptions.py:7-39`; каждое
  событие вызывает `rules.on_event` через `_handler`.
- Действия используют `rule.author` и `rule.actions`
  (`services/actions/assign.py:11`, `status.py:9`, `comment.py:9`, `task.py:9`);
  у робота те же поля, поэтому реализации переиспользуются без копии.
- Очистки нет: у автоматизации только `automation_tick` и
  `tasks_automation_tick` (`backend/config/cron.py:144-149`); предела 20
  действий нет (`services/chain.py:10,64`; `forms.py:124` — formset без
  `max_num`).
- Выключения при увольнении нет: подписки на `core.user_dismissed`
  (`backend/apps/core/services/accounts.py:271`) в автоматизации нет, правил в
  `backend/apps/org/services/people.py:10-29` не касаются. Для роботов это
  требуется FR-1256 и делается в 039; FR-812 в части правил — известный
  дефект CAP-66 вне среза.
- Миграция автоматизации — `backend/apps/automation/migrations/0001_initial.py`;
  новая — `0002`, только добавляющая.

## Модель данных

Новые таблицы `automation` (миграция `0002`, без изменений `Rule`):

**`StageRobot`** — робот стадии:

| Поле | Тип | Ограничения |
|---|---|---|
| `name` | CharField(150) | 1…150, проверка формы и службы |
| `subject_type` | CharField(16) | только `task` (TextChoices с одним значением) |
| `scope` | CharField(16) | `global` / `task_author` |
| `author` | FK `core.User`, PROTECT | `related_name="stage_robots"` |
| `stage` | CharField(16) | `new` / `in_progress` / `waiting` / `done`; тест сверяет с `Task.Status.values` |
| `priority` | PositiveSmallInteger | 100 по умолчанию, CHECK 1…999 |
| `enabled` | Boolean | по умолчанию `False` |
| `created_at`, `updated_at` | DateTime | как у `Rule` |

CHECK `subject_scope`: `subject_type='task'` и `scope in ('global','task_author')`.
Индекс `(subject_type, stage, enabled)`.

**`StageRobotAction`** — действие: `robot` (CASCADE, `related_name="actions"`),
`order`, `kind`, `params` JSON, `delay_seconds` (CHECK ≤ 2 592 000); уникальность
`(robot, order)`, CHECK `order ≥ 1`.

**`StageRobotRun`** — запуск: `robot` (PROTECT, `related_name="runs"`),
`subject_type`, `subject_id`, `event`, `event_id`, `chain_id`, `root_run_id`,
`depth`, `status` (running/done/skipped/failed), `reason`, `created_at`,
`finished_at`. Уникальность `(robot, event_id)`; индексы
`(subject_type, subject_id, created_at)`, `(status, created_at)`, `(chain_id)`.

**`StageRobotActionRun`** — журнал и очередь: `run` (CASCADE,
`related_name="actions"`), `action` (SET_NULL), `order`, `kind`, `status`
(pending/running/done/skipped/failed), `reason`, `due_at`, `started_at`,
`finished_at`. Уникальность `(run, order)`; индекс `(status, due_at)`.

Имена ограничений и индексов — префикс `automation_stage_robot_*`, как принято
в `CONTRACT-013`.

## Контракты

- **Событие.** Робот получает `tasks.task_status_changed` с `after`; запуск
  создаётся, только если `after == robot.stage` и робот включён.
- **Порядок.** На одно событие: сначала подходящие роботы (приоритет, pk),
  затем правила (приоритет, pk), в одной цепочке.
- **Идемпотентность.** `(robot, event_id)` уникален; повторная доставка и
  перезапуск очереди второго запуска не дают.
- **Действия.** Тот же реестр `automation_actions`; 1…20 действий; задержка
  0…30 дней; ошибка одного действия не отменяет следующие.
- **Предел 20.** В цепочке — не больше 20 выполненных действий суммарно по
  роботам и правилам; форма не принимает больше 20 действий в одном объекте;
  отложенное действие начинает новую цепочку и новый счёт (решение 12
  SPEC-013). При исчерпании бюджета остальные действия пропускаются с записью.
- **Права.** `automation.manage` — глобальные; автор задачи с `tasks.use` —
  свои; наблюдатель не настраивает; уволенный автор — роботы выключаются.
- **Журнал.** Отдельные страницы запусков роботов; изменения робота — в аудит
  (`automation.stage_robot_created/updated/enabled/disabled`).
- **Очистка.** Три года; удаляются `RuleRun`/`StageRobotRun` вместе с
  действиями; аудит не чистится.
- **Уведомления.** Вид `automation.rule_notice` без изменений; каталог не
  растёт.

## Интеграции

Внешних систем нет. Задача публикует то же событие шины; новых маршрутов
наружу и секретов нет. Ночная очистка — внутренняя задача RQ.

## Изменения по файлам

### Backend

1. `backend/apps/automation/models.py` — четыре модели и их ограничения;
   `backend/apps/automation/migrations/0002_stage_robots.py` — только
   добавление таблиц и индексов.
2. `backend/apps/automation/services/chain.py` — ключи цепочки становятся парами
   `("rule", pk)` / `("robot", pk)`; добавляется счётчик действий и методы
   `can_action()` / `count_action()`; `child` принимает вид и номер. Глубина 3
   и запрет повтора сохраняются.
3. `backend/apps/automation/services/rules.py` — вызовы цепочки переводятся на
   пары; в цикле действий проверяется бюджет 20, остаток пропускается с
   причиной «предел 20 действий».
4. `backend/apps/automation/services/stage_robots.py` — новый модуль: выбор
   подходящих роботов на событие, `StageRobotRun` с `event_id`, выполнение
   действий через общий исполнитель, отмена при выключении.
5. `backend/apps/automation/services/actions/__init__.py` — общий исполнитель
   принимает модель строки действия и владельца (`Rule` или `StageRobot`);
   `run_rule` остаётся тонкой обёрткой; обработчики не дублируются.
6. `backend/apps/automation/services/tick.py` — `run_due` обрабатывает
   `RuleActionRun` и `StageRobotActionRun` одним проходом; `cancel_rule`
   дополняется `cancel_robot`; зависшие строки обоих видов помечаются `failed`.
7. `backend/apps/automation/services/dispatch.py` — новый диспетчер: начать
   цепочку, выполнить роботов стадии, затем правила; для остальных событий —
   только правила. `subscriptions.py` вызывает диспетчер.
8. `backend/apps/automation/services/access.py` — `can_manage_robot`,
   `visible_robots` по тем же правилам; `can_view_page` не меняется. Новая
   подписка на `core.user_dismissed` (по образцу `apps/knowledge/apps.py:23`)
   выключает роботов уволенного автора и отменяет их отложенные действия.
   Для правил такой подписки в HEAD нет: FR-812 в части правил — известный
   дефект CAP-66, в срез 039 не входит (см. `crm-work/slice039/facts.md` §4).
9. `backend/apps/automation/services/validation.py` — `validate_robot`:
   субъект, область, стадия, приоритет, задержка, действия, подстановки;
   общий предел 20 действий для правила и робота (этап 1 — только предел,
   этап 3 — `validate_robot`).
10. `backend/apps/automation/forms.py` — `StageRobotForm`,
    `StageRobotActionForm(Set)`; `max_num=20`, `validate_max=True` для обоих
    формсетов; стадия — выбор из четырёх; параметры — JSON, как у правил.
11. `backend/apps/automation/views.py`, `urls.py`, `templates/automation/` —
    вкладки «Правила» / «Роботы стадий», список, форма, переключение, журнал
    роботов; меню и порядок 66 не меняются.
12. `backend/apps/automation/audit_labels.py` — русские подписи новых действий.
13. `backend/apps/automation/tasks.py` — `automation_retention()`;
    `backend/config/cron.py` — регистрация в 04:45 UTC (cron 49).

### Документы

14. `docs/reference/capabilities.md` — CAP-74 → MVP; CAP-72 → MVP после
    приёмки, пометка об исключённом внешнем вызове; абзац о закрытии строк.
15. `specs/039-stage-robots/acceptance.md` — отчёт приёмки.

### Тесты

16. `backend/tests/test_stage_robots.py` — запуск на вход в стадию, чужая
    стадия, выключенный робот, повторная доставка, порядок «робот → правило»,
    общая глубина, предел 20, отложенное действие и отмена, отсутствие ПДн в
    уведомлениях и журнале, новое поведение без роботов.
17. `backend/tests/test_stage_robots_access.py` — администратор, автор задачи,
    наблюдатель, уволенный автор, прямой адрес.
18. `backend/tests/test_stage_robots_pages.py` — вкладки, список, форма,
    журнал, 360 px (серверная разметка), отсутствие нового пункта меню.
19. `backend/tests/test_automation_retention.py` — удаление старше трёх лет для
    правил и роботов, сохранение аудита, идемпотентность.
20. `backend/tests/test_automation_chain.py` — предел 20 и пары ключей;
    `test_automation_rules.py` / `test_automation_actions.py` — обновление под
    общий исполнитель; `test_permissions.py` — число прав не изменилось;
    миграционный тест `automation 0002` — в `test_stage_robots.py`; SQL доски
    «Стадии» — `test_tasks_boards.py` (число запросов не выросло).

## Порядок этапов

1. **Модели и защита цепочки.** Модели, миграция, пары ключей, счётчик
   действий, форма `max_num=20`, тесты RED → GREEN. Общие файлы:
   `models.py`, `migrations/0002`, `chain.py`, `rules.py`, `forms.py`,
   `services/validation.py` (только предел 20). Ревью, коммит.
2. **Движок роботов.** `stage_robots.py`, общий исполнитель действий, tick,
   диспетчер и подписка, тесты запуска/порядка/идемпотентности/задержки.
   Общие файлы: `services/stage_robots.py`, `services/actions/__init__.py`,
   `services/tick.py`, `services/dispatch.py`, `subscriptions.py`. Ревью,
   коммит.
3. **Права, формы, страницы.** `access.py`, `validation.py`, формы и шаблоны,
   вкладки, журнал, аудит-подписи, подписка на увольнение, тесты доступа и
   страниц. Общие файлы: `services/access.py`, `services/validation.py`,
   `apps.py` (подписка), `forms.py` (робот), `views.py`, `urls.py`,
   `templates/automation/`. Ревью, коммит.
4. **Очистка журнала.** `tasks.py`, `config/cron.py`, тест трёх лет; проверка
   cron 49. Ревью, коммит.
5. **Карта, приёмка, браузер.** CAP-74 → MVP и пометка о внешнем вызове в
   карте; `acceptance.md`; минимальный браузерный проход; полный прогон и
   замеры; отчёт приёмки. После ревью приёмки — CAP-72 → MVP. Ревью приёмки.

Долгие прогоны — `systemd-run --user` со `*.status`/`*.log`/`*.exit`; тесты с
общей базой — под замком `crm-work/slice039/test.lock`, последовательно. Общий
файл — один автор за раз. Секреты в отчётах — `***`.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1251, FR-1265 | `test_stage_robots.py` (поля, валидация), `test_stage_robots_pages.py` (форма) |
| FR-1252 | `test_stage_robots.py` (вход в стадию, чужая стадия, создание/правка не запускают) |
| FR-1253 | `test_stage_robots.py` (повторная доставка, уникальность) |
| FR-1254, FR-1266 | `test_stage_robots.py` (реестр действий, ошибка одного не отменяет другие) |
| FR-1255 | `test_stage_robots.py` (задержка, tick, отмена, зависание) |
| FR-1256 | `test_stage_robots_access.py` (администратор, автор, наблюдатель, увольнение) |
| FR-1257 | `test_stage_robots.py` (порядок, общая глубина, остановка) |
| FR-1258 | `test_stage_robots.py`, `test_stage_robots_pages.py` (журнал, аудит) |
| FR-1259 | `test_stage_robots_pages.py` (вкладки, меню не выросло) |
| FR-1260 | `test_automation_retention.py` (три года, аудит цел) |
| FR-1261 | `test_stage_robots.py` (нет названия/описания/ФИО/адреса) |
| FR-1262 | `test_stage_robots.py` (без роботов прежнее поведение), миграционный тест |
| FR-1263 | ворота карты после правки |
| FR-1264 | браузерный проход и отчёт приёмки |
| FR-1267 | `test_automation_chain.py`, `test_stage_robots.py` (предел 20 на запуск и цепочку) |
| NFR-889 | замер проверки при 200 роботах/правилах, тест tick ≤ 2 мин |
| NFR-890 | `test_sd_board_queries.py`, тест числа SQL доски задач |
| NFR-891 | браузерный проход 360 px и серверная разметка |
| NFR-892 | тест ПДн в уведомлениях и журнале |
| NFR-893 | тест индексов, замер очистки на объёме |
| NFR-894 | проверка миграций и логов на секреты/ПДн |

Дополнительно: `python3 tools/sdd.py проверить`, `python3 -m unittest discover
-s tools`, полный pytest на PostgreSQL, E2E-минимум по FR-1264.

## Риски

- **Два механизма разойдутся** — средняя — общий исполнитель действий,
  цепочка, tick, права и очистка; ревью проверяет отсутствие копии.
- **Двойной запуск робота и правила** — средняя — порядок «робот → правило»
  и общая цепочка; тест на цикл и предел.
- **Предел 20 сломает существующие правила** — низкая — правила с >20
  действиями исполняются до бюджета с записью; форма не даёт создать новые;
  тест совместимости.
- **Очистка заблокирует таблицы** — низкая — удаление порциями, ночью, с
  индексом по `created_at`; тест на объёме.
- **Числа ворот разъедутся** — низкая — карта меняется в одном этапе, ворота
  проверяются после каждой правки.
- **Браузерный проход на общем стенде** — средняя — только после чужих
  прогонов, под замком; минимальный набор.

## Точные числа после среза

Права **37** (без новых), cron **49** (`automation_retention`), `POINTS` **35**,
меню администратора **37**, уведомления **66**, назначения `StoredFile` **11**;
миграций: `automation 0002` одна, `core` не меняется. Карта: CAP-74 → MVP в
этом срезе, CAP-72 → MVP после приёмки.