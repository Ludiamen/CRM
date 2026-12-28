---
id: ACCEPT-047
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-047, PLAN-047, TASKS-047
---

# Приёмка среза 047: уведомления о старте опроса по предложениям

Срез реализован по утверждённым SPEC-047, PLAN-047 и TASKS-047 (подписаны
владельцем 2026-12-28) и дизайну
`docs/superpowers/specs/2026-12-28-poll-start-notifications-design.md`.

## Что сделано

- **Вид уведомления:** `polls.feedback_started` в `apps/polls/notify_kinds.py`
  («Новый опрос по предложениям», модуль «Опросы», order 84, портальный по
  умолчанию, `channels=None`, внешний текст без содержимого обращений),
  зарегистрирован в `PollsConfig.ready()` через точку `notification_kinds`;
  каталог уведомлений 70 → 71.
- **Служба `apps/polls/services/notifications.py`:** `feedback_poll_started(poll, actor)`
  одним ORM-запросом читает авторов связанных обращений (`PollOption.feedback_item`),
  объединяет их с держателями `feedback.manage`, исключает автора опроса и
  дедуплицирует по `pk`; каждому получателю — один `Draft` с текстом «Новый опрос
  по предложениям», ссылкой `/polls/<id>/` и `object_ref="polls.poll:<id>"`,
  один вызов `dispatch.create`.
- **Отправка:** вызов из `polls.services.create.create_poll` после фиксации
  транзакции; ручные опросы без связанных обращений и отклонённое создание
  уведомлений не порождают; аудит `poll.created` не менялся.
- **Границы:** миграций и изменений схемы, страниц опросов/голосования/обратной
  связи, прав и меню нет; внешние каналы для вида не включались; тексты
  обращений, вариантов и ФИО в уведомления не попадают.
- **Точные числа каталога:** обновлены на +1 вид во всех девяти хранителях
  (`test_notify_catalog*.py`, `test_notify_prefs.py`, `test_kb_boundaries.py`,
  `test_collabs_deploy.py`, `test_messenger_deploy.py`, `test_zabbix_deploy.py`,
  `test_messenger_notify_2.py`, `test_feedback_comments.py`).

## Требования

| Требование | Где закрыто |
|---|---|
| FR-1322 | `test_poll_notifications.py::test_catalog_has_feedback_started_kind`, `test_notify_catalog.py` (строка каталога, order 84, модуль «Опросы»), `test_notify_catalog_2.py`, `test_notify_prefs.py` |
| FR-1323 | `test_poll_notifications.py` (авторы и модераторы, без автора опроса, автор-модератор не дублируется, автор обращения-модератор не создатель опроса), браузер 047 |
| FR-1324 | `test_poll_notifications.py` (ручной опрос и ошибка создания без уведомлений, один Draft на получателя), регрессия `test_feedback_polls.py`, `test_polls_*` |
| FR-1325 | `test_poll_notifications.py` (текст, url, object_ref, отсутствие названий/текстов обращений и ФИО), браузер 047 (переход по уведомлению) |
| FR-1326 | регрессия целевых файлов, точные числа каталога +1, полный серверный прогон; `makemigrations --check` — `No changes detected` |
| NFR-914 | `test_poll_notifications.py` (нет текстов/ПДн в Notification, `poll.created` без изменений) |
| NFR-915 | `test_poll_notifications.py::test_author_query_count_constant_with_many_linked_items` (ровно 1 запрос к `feedback_feedbackitem` при 2 и 4 связанных обращениях), `crm-work/slice047/perf.md` |

## Проверки

- **Целевые тесты:** `test_poll_notifications.py` — **7 passed** (включая
  добавленный после ревью этапа 1 тест дедупликации «автор обращения =
  модератор ≠ создатель опроса»); целевой прогон этапа 1 и регрессии —
  **139 passed** до уточнения двух ожиданий тестов, затем **30 passed** на 6 тестах до добавления теста дедупликации
  (`test_poll_notifications.py`, `test_notify_catalog_2.py`; с ним — 31); независимый
  ревьюер Qwen прогнал самостоятельно целевые файлы, шесть файлов точных чисел
  и регрессию опросов — **164 passed** на HEAD `4f4a749c`.
- **Полный серверный прогон (T-47006):** `crm-work/slice047/full.log` — **6693 passed, 5 deselected,
  3 warnings** за 54:46, `full.exit=0` на HEAD `7cbcb4a4` (чистый прогон без
  параллельных тестовых контейнеров; первый фон был остановлен из-за
  параллельного запуска тестов ревьюером на той же тестовой БД).
- **Ворота SDD:** `python3 tools/sdd.py проверить` — 0 ошибок, 4 прежних
  предупреждения вне среза 047; `python3 -m unittest discover -s tools -p
  "test_*.py"` — 176 OK (1 skipped).
- **Стенд (T-47004):** `https://192.168.202.111:8031/health/` — 200;
  `makemigrations --check` — `No changes detected`; каталог на стенде — 71 вид,
  `polls.feedback_started` order 84, модуль «Опросы», портальный,
  `channels=None`; создание опроса из обращений на стенде породило 30
  уведомлений вида (авторы и модераторы); `crm-work/slice047/stand-check.log`.
- **Браузер T-47005 (Яндекс Браузер, Playwright):** **12/12** — форма опроса по
  предложениям, создание опроса из двух обращений, уведомление каждому автору
  и модератору в `/notifications/` без названий/текстов обращений, переход по
  ссылке уведомления на `/polls/<id>/`, отсутствие уведомления у автора
  опроса, наличие нового вида в настройках `/me/notifications/`, 360 px без
  горизонтальной прокрутки; `crm-work/slice047/browser/results.json`.
- **NFR-915 (T-47006):** `crm-work/slice047/perf.md` — запрос авторов один и не
  зависит от числа вариантов (2 и 4 обращения), получатели дедуплицируются до
  одного `dispatch.create`.
- **Ревью кода этапа 1:** независимый ревьюер `alibaba-token-plan/qwen3.8-flash`
  — **«Годен», блокеров нет** (`docs/reviews/CODE-047-stage1.md`); замечание
  об усилении теста пересечения групп закрыто тестом
  `test_item_author_who_is_moderator_but_not_poll_author_gets_one_notification`.
- **Ревью приёмки:** независимый ревьюер `alibaba-token-plan/qwen3.8-flash` — **«Годна», блокеров нет** (`docs/reviews/ACCEPT-047.md`).

## Остаточные замечания (не блокеры)

- Уведомление только портальное по умолчанию; внешние каналы, напоминания и
  уведомления о голосовании/завершении/результатах опроса вне рамок среза.
- Рассылка после коммита не обёрнута в перехват исключения — как в остальных
  службах портала и по PLAN-047; опрос при сбое рассылки уже создан.
- Устаревшие комментарии о числе строк в `test_notify_prefs.py` и
  `test_notify_catalog_2.py` существуют до среза; строгие списки в assert
  обновлены точно.
