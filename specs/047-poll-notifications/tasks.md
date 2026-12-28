---
id: TASKS-047
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-047
основан_на: PLAN-047 sha256:bf1e50d2661059f9398962c10c15d7ac85719abb9050617e95d15d537afec1ef
подпись: Максим | 2026-12-28T10:07+03:00 | sha256:95700484fb00077c7557df2d9a58162ce3fdcbc3e94af8c8d4aedadd3a686d0e
---

# Задачи среза 047

## Этап 1 — вид, служба и отправка уведомлений

- [x] T-47001 [code] RED: вид `polls.feedback_started` (order 84, модуль
  «Опросы», портальный, без текста/ПДн); уведомление авторам связанных обращений
  и держателям `feedback.manage`, кроме автора опроса, без дублей; ручной опрос
  без обращений и ошибка создания без уведомлений; текст/url/object_ref без
  названий и текстов обращений; точные числа каталога 70 → 71 —
  `backend/tests/test_poll_notifications.py`,
  `backend/tests/test_notify_catalog.py`,
  `backend/tests/test_notify_catalog_2.py`,
  `backend/tests/test_notify_prefs.py`,
  `backend/tests/test_kb_boundaries.py`,
  `backend/tests/test_collabs_deploy.py`,
  `backend/tests/test_messenger_deploy.py`,
  `backend/tests/test_zabbix_deploy.py`,
  `backend/tests/test_messenger_notify_2.py`,
  `backend/tests/test_feedback_comments.py` — (FR-1322…1326, NFR-914…915).
- [x] T-47002 [code] Реализация: `polls/notify_kinds.py`, регистрация в
  `PollsConfig.ready()`, служба `polls/services/notifications.py`
  (`feedback_poll_started`), вызов из `polls/services/create.py` после
  транзакции; миграций нет —
  `backend/apps/polls/notify_kinds.py`,
  `backend/apps/polls/services/notifications.py`,
  `backend/apps/polls/services/create.py`,
  `backend/apps/polls/apps.py` — (FR-1322…1326, NFR-914…915).
- [x] T-47003 [review] Независимое ревью этапа 1 (вид, получатели, приватность,
  совместимость) — `docs/reviews/CODE-047-stage1.md` — (FR-1322…1326).

## Этап 2 — приёмка

- [x] T-47004 [code] Стенд: миграций нет, пересборка не требуется для схемы;
  проверить создание опроса из обращений на стенде и уведомления в
  `/me/notifications/` у авторов/модераторов; артефакты —
  `crm-work/slice047/stand-check.*` — (FR-1322…1325).
- [x] T-47005 [arch] Браузерный проход: опрос из двух обращений, уведомление
  автору обращения и модератору, отсутствие уведомления у автора опроса,
  страница `/polls/<id>/`; артефакты — `crm-work/slice047/browser/` —
  (FR-1323, FR-1325).
- [x] T-47006 [arch] Полный серверный прогон в исправленном окружении и
  проверка NFR-915; артефакты — `crm-work/slice047/full.*`,
  `crm-work/slice047/perf.*` — (FR-1326, NFR-915).
- [x] T-47007 [code] Отчёт приёмки — `specs/047-poll-notifications/acceptance.md`;
  независимое ревью — `docs/reviews/ACCEPT-047.md` — (все FR/NFR).
