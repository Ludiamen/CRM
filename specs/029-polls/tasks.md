---
id: TASKS-029
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-029
основан_на: PLAN-029 sha256:c4b2bbe9346e614e4c79638ccc9c4a858a4aa04e8aaa9b1d31b0221030a9dfab
подпись: Максим | 2026-12-30T11:23+03:00 | sha256:82f6e7dd684db7d5e63f0d986aefa89066a59c86b4d37ec52a3f79c172984416
---

# Задачи среза 029

## Этап 1 — приложение, модели и службы

- [x] T-29001 [code] Приложение `apps.polls`: пять моделей (`Poll`,
  `PollQuestion`, `PollOption`, `PollBallot`, `PollVote`), ограничения,
  индексы, миграция `polls 0001_initial`, регистрация в `INSTALLED_APPS` и
  `config/urls.py` — (`backend/apps/polls/models.py`,
  `backend/apps/polls/migrations/0001_initial.py`) — (FR-1123, FR-1136).
- [x] T-29002 [code] Служба создания `create_poll` с пределами, датой по
  Москве, транзакцией и журналом `poll.created` без текстов —
  `backend/apps/polls/services/create.py` — (FR-1123, FR-1125, FR-1132).
- [x] T-29003 [code] Служба голосования `vote`: одна попытка, все вопросы,
  одиночный/множественный выбор, принадлежность варианта, срок, гонка
  `IntegrityError`, `VoteError` — `backend/apps/polls/services/vote.py` —
  (FR-1128, FR-1130, NFR-825).
- [x] T-29004 [code] Службы списка и результатов: порядок активные выше
  завершённых, аннотация числа вопросов, агрегаты и проценты, имена только в
  именованном режиме — `backend/apps/polls/services/listing.py`,
  `backend/apps/polls/services/results.py` — (FR-1126, FR-1129, FR-1131,
  NFR-824, NFR-826).
- [x] T-29005 [code] Тесты служб: создание и пределы, голосование и
  валидация, срок, результаты, анонимность, список —
  `backend/tests/test_polls_create.py`, `test_polls_vote.py`,
  `test_polls_results.py` — (FR-1123…FR-1131, NFR-824…826).
- [x] T-29006 [code] Индекс `PollVote.question` (миграция `0002`) и тесты
  границ: импорты, каскады, обратимость миграции, ветка гонки —
  `backend/apps/polls/migrations/0002_vote_question_index.py`,
  `backend/tests/test_polls_boundaries.py` — (FR-1136, NFR-825, NFR-829).

## Этап 2 — список, создание и меню

- [x] T-29007 [code] Страницы списка и создания: `list_page`, `new`,
  `require_permission`, разбор динамических вопросов, ошибки сохраняют ввод,
  редирект после создания — `backend/apps/polls/views.py`,
  `backend/apps/polls/urls.py` — (FR-1124…FR-1127, FR-1133).
- [x] T-29008 [code] Шаблоны `polls/list.html`, `polls/new.html`, внешние
  `static/polls/polls.css` и `polls.js` без inline-скриптов; портальный
  виджет даты окончания — (FR-1126, FR-1135, NFR-828).
- [x] T-29009 [code] Пункт меню «Опросы» (order 9, всем вошедшим),
  регистрация через точку `menu_items` и обновление точных списков меню
  31 → 32 / 27 → 28 — `backend/apps/polls/menu.py` — (FR-1133).
- [x] T-29010 [code] Журнал `poll.created` без текстов и переводы полей
  `anonymity`/`questions` в `audit_labels.py` — (FR-1132).
- [x] T-29011 [code] Тесты страниц списка и создания: права, 403, форма,
  ошибки, порядок списка, журнал, виджет даты, меню —
  `backend/tests/test_polls_pages.py` — (FR-1124…FR-1126, FR-1132, FR-1133,
  FR-1135).
- [x] T-29012 [review] Независимое ревью этапа 2 (после доработки) —
  `docs/reviews/CODE-029-stage2.md` — (FR-1124…FR-1126, FR-1133).

## Этап 3 — страница опроса, голосование и результаты

- [x] T-29013 [code] Страница `/polls/<id>/`: форма до голосования,
  результаты после голосования/окончания, 404, POST-голосование с CSRF и
  flash-ошибками — `backend/apps/polls/views.py`,
  `backend/templates/polls/detail.html` — (FR-1127, FR-1128, FR-1130).
- [x] T-29014 [code] Результаты в шаблоне: числа, проценты, полосы
  `<progress aria-label>`, имена только в именованном режиме, ссылки на
  обращения среза 045 — `backend/templates/polls/detail.html` — (FR-1129,
  FR-1131, FR-1135, NFR-826).
- [x] T-29015 [code] Тесты страницы, голосования и результатов: голос,
  повтор, анонимность, срок, 404, число запросов —
  `backend/tests/test_polls_detail.py`, `test_polls_results.py` — (FR-1127…
  FR-1131, NFR-824, NFR-826).
- [x] T-29016 [code] E2E-сценарии среза: создание и голосование,
  анонимность, 360 px — `backend/tests/e2e/test_t29_polls.py` — (FR-1134,
  FR-1135, NFR-828).
- [x] T-29017 [code] Точные списки и документация среза: тесты меню и
  приёмка — `specs/029-polls/acceptance.md` — (FR-1133, FR-1136).
- [x] T-29018 [review] Независимое ревью этапа 3 (страница, голосование,
  результаты) — `docs/reviews/CODE-029-stage3.md` — (FR-1127…FR-1131,
  NFR-825, NFR-826, NFR-828).

## Этап 4 — приёмка

- [x] T-29030 [code] Исправления после полного прогона: ключ журнала
  `anonymity`/`questions`, списки меню 31 → 32 и 27 → 28 — (FR-1132, FR-1133).
- [x] T-29031 [arch] Браузерный проход 3 теста × 4 браузера (Chromium,
  Firefox, Edge, Яндекс Браузер) — (FR-1134, NFR-828).
- [x] T-29032 [arch] Полный серверный прогон и фиксация NFR-827 в backlog —
  `crm-work/slice029/full.log` — (NFR-827, NFR-830).
- [x] T-29033 [review] Ревью приёмки — `docs/reviews/ACCEPT-029.md` («Принято»)
  — (все FR/NFR).
