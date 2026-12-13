---
id: TASKS-039
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-039
основан_на: PLAN-039 sha256:02aa1e6baabd1a2c21bfb6623aed36b14f9e399fb5ac1f889a09e5dd063d2390
подпись: Максим | 2026-12-13T20:15+03:00 | sha256:4b85703d26b19c8cadf6709c4961220f904648f3dc089975c029426b8bf25d42
---

# Задачи среза 039

Этапы идут последовательно; следующий не начинается, пока предыдущий не закрыт
независимым ревью. Внутри этапа сначала падающие тесты (RED), затем реализация
до зелёного (GREEN). Общий файл — один автор за раз: `models.py` и миграция —
T-39002; `chain.py` — T-39003; `forms.py` — T-39004 и T-39015 (разные участки,
но один автор в момент правки); `services/actions/__init__.py` — T-39008;
`services/tick.py` — T-39009; `subscriptions.py` — T-39010; `access.py` —
T-39013; `apps.py` (подписка на увольнение) — T-39013; `validation.py` —
T-39004 (предел 20) и T-39014 (`validate_robot`), один автор в момент правки;
`views.py`, `urls.py`, `templates/automation/` — T-39015; `config/cron.py` —
T-39019; `docs/reference/capabilities.md` — T-39021 и T-39026. Прогоны с общей
базой — под замком `crm-work/slice039/test.lock`, только после завершения
чужого прогона; долгие — `systemd-run --user`.

## Этап 1 — модели, цепочка, предел 20 действий

- [x] T-39001 [code] RED: тесты моделей и ограничений `StageRobot` (поля,
  стадия из четырёх, приоритет 1…999, задержка ≤ 30 дней, уникальность
  `(robot, event_id)`); тесты цепочки на парах ключей и бюджете 20 действий;
  тест формы: больше 20 действий не принимается — `backend/tests/test_stage_robots.py`,
  `backend/tests/test_automation_chain.py` — (FR-1251, FR-1267).
- [x] T-39002 [code] Модели `StageRobot`, `StageRobotAction`, `StageRobotRun`,
  `StageRobotActionRun` и миграция `automation 0002`; индексы и CHECK по
  PLAN-039; тесты: сверка `StageRobot.Stage` с `Task.Status.values`,
  идемпотентность миграции на пустой базе и на базе с данными; контроль, что
  число прав не изменилось — `backend/apps/automation/models.py`,
  `backend/apps/automation/migrations/0002_stage_robots.py`,
  `backend/tests/test_stage_robots.py`,
  `backend/tests/test_permissions.py` — (FR-1251, FR-1262).
- [x] T-39003 [code] Цепочка: ключи `("rule", pk)` / `("robot", pk)`, счётчик
  действий, `can_action()`/`count_action()`, `child(kind, pk)`; правило
  проверяет бюджет перед каждым действием и пишет пропуск остатка с причиной;
  `rule_id`-вызовы обновлены — `backend/apps/automation/services/chain.py`,
  `backend/apps/automation/services/rules.py` — (FR-1257, FR-1267).
- [x] T-39004 [code] Формсет правила: `max_num=20`, `validate_max=True`;
  служба проверки отклоняет больше 20 действий — `backend/apps/automation/forms.py`,
  `backend/apps/automation/services/validation.py` — (FR-1267).
- [x] T-39005 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-039-stage1.md` — (FR-1251, FR-1257, FR-1267).

## Этап 2 — движок робота стадии

- [x] T-39006 [code] RED: запуск только при входе в стадию; чужая стадия,
  выключенный робот, создание и правка задачи запуска не дают; повторная
  доставка не создаёт второй запуск; порядок «роботы → правила»; общая
  глубина 3; задержка и отмена; ошибка действия не останавливает следующие;
  в уведомлениях и журнале нет названия, описания, комментариев, ФИО и адреса;
  без роботов поведение прежнее — `backend/tests/test_stage_robots.py` —
  (FR-1252, FR-1253, FR-1254, FR-1255, FR-1257, FR-1261, FR-1262, FR-1266,
  NFR-892).
- [x] T-39007 [code] `services/stage_robots.py`: выбор роботов по событию и
  стадии, `StageRobotRun` с `event_id`, отмена при выключении, аудит —
  `backend/apps/automation/services/stage_robots.py` — (FR-1252, FR-1253,
  FR-1258).
- [x] T-39008 [code] Общий исполнитель действий принимает модель строки и
  владельца (`Rule` или `StageRobot`); `run_rule` — тонкая обёртка; обработчики
  не копируются; тесты правил и действий обновлены под общий исполнитель —
  `backend/apps/automation/services/actions/__init__.py`,
  `backend/tests/test_automation_rules.py`,
  `backend/tests/test_automation_actions.py` — (FR-1254, FR-1266).
- [x] T-39009 [code] `tick.run_due` обрабатывает отложенные строки правил и
  роботов; `cancel_robot`; зависшие строки обоих видов — `failed` —
  `backend/apps/automation/services/tick.py` — (FR-1255).
- [x] T-39010 [code] Диспетчер события: одна цепочка, сначала роботы, затем
  правила, для остальных событий — только правила; `subscriptions.py`
  вызывает диспетчер — `backend/apps/automation/services/dispatch.py`,
  `backend/apps/automation/subscriptions.py` — (FR-1257).
- [ ] T-39011 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-039-stage2.md` — (FR-1252…1258, FR-1266).

## Этап 3 — права, форма, страницы, журнал

- [ ] T-39012 [code] RED: доступ (администратор, автор задачи, наблюдатель,
  уволенный автор, прямой адрес), вкладки, список, форма, журнал, отсутствие
  нового пункта меню — `backend/tests/test_stage_robots_access.py`,
  `backend/tests/test_stage_robots_pages.py` — (FR-1256, FR-1259).
- [ ] T-39013 [code] `access.can_manage_robot`, `visible_robots`; новая
  подписка на `core.user_dismissed` (образец — `apps/knowledge/apps.py:23`)
  выключает роботов уволенного автора и отменяет их отложенные действия;
  правила не трогаются: FR-812 в части правил — известный дефект CAP-66 вне
  среза (записано в `crm-work/slice039/facts.md` §4) —
  `backend/apps/automation/services/access.py`, `backend/apps/automation/apps.py` —
  (FR-1256).
- [ ] T-39014 [code] `validate_robot`: субъект `task`, область, стадия,
  приоритет, задержка, действия, подстановки FR-817; отклонения с понятным
  сообщением — `backend/apps/automation/services/validation.py` — (FR-1251,
  FR-1265).
- [ ] T-39015 [code] `StageRobotForm`, `StageRobotActionFormSet` (`max_num=20`),
  вкладки «Правила» / «Роботы стадий», список, форма, переключение, журнал;
  меню order 66 не меняется — `backend/apps/automation/forms.py`,
  `backend/apps/automation/views.py`, `backend/apps/automation/urls.py`,
  `backend/templates/automation/` — (FR-1259).
- [ ] T-39016 [code] Русские подписи новых событий аудита —
  `backend/apps/automation/audit_labels.py` — (FR-1258).
- [ ] T-39017 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-039-stage3.md` — (FR-1256, FR-1259, FR-1265).

## Этап 4 — очистка журнала

- [ ] T-39018 [code] RED: строки старше трёх лет удаляются для правил и
  роботов; свежие остаются; аудит цел; повторный запуск идемпотентен —
  `backend/tests/test_automation_retention.py` — (FR-1260).
- [ ] T-39019 [code] `automation_retention()` удаляет порциями; регистрация в
  04:45 UTC, cron 49; тест счётчика cron обновлён —
  `backend/apps/automation/tasks.py`, `backend/config/cron.py` — (FR-1260).
- [ ] T-39020 [review] Независимое ревью этапа 4 —
  `docs/reviews/CODE-039-stage4.md` — (FR-1260).

## Этап 5 — карта, приёмка, браузер

- [ ] T-39021 [code] Карта: CAP-74 → MVP; CAP-72 остаётся «позже» до приёмки
  (в строке — пометка об исключённом внешнем вызове); абзац о закрытии строк;
  ворота и счётчики сверены — `docs/reference/capabilities.md` — (FR-1263).
- [ ] T-39022 [arch] Минимальный браузерный проход: доска заявок, правило со
  сменой статуса, страница роботов и журнал, 360 px; артефакты —
  `crm-work/slice039/browser/` — (FR-1264, NFR-891).
- [ ] T-39023 [arch] Полный серверный прогон `systemd-run --user` и замеры
  NFR-889/893, SQL досок (`backend/tests/test_sd_board_queries.py`,
  `backend/tests/test_tasks_boards.py`, NFR-890), проверка миграций и логов на
  секреты/ПДн (NFR-894) — `crm-work/slice039/full.*`,
  `crm-work/slice039/load/` — (NFR-889, NFR-890, NFR-893, NFR-894).
- [ ] T-39024 [code] Отчёт приёмки — `specs/039-stage-robots/acceptance.md` —
  (все FR/NFR).
- [ ] T-39025 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-039.md` — (все).
- [ ] T-39026 [code] После ревью приёмки: CAP-72 → MVP в карте, ворота и
  счётчики сверены — `docs/reference/capabilities.md` — (FR-1263).

## Точные числа и границы

- После среза: права **37**, cron **49**, `POINTS` **35**, меню **37**,
  уведомления **66**, `StoredFile` **11**; миграция `automation 0002`.
- Не входят: входящий внешний вызов, робот стадии для заявок, свои схемы
  стадий, новые действия, CAP-104.
- Сброс стенда и удаление данных — только по решению владельца; секреты в
  отчётах — `***`.