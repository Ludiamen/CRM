---
id: REV-PLAN-029
вид: отчёт
статус: черновик
версия: 1
проверяет: PLAN-029 sha256:c4b2bbe9346e614e4c79638ccc9c4a858a4aa04e8aaa9b1d31b0221030a9dfab
исполнитель: alibaba-token-plan/qwen3.8-max
дата: 2026-12-30
---

# Ревью PLAN-029 «План среза 029: опросы» (восстановленный документ)

Проверяющий — `alibaba-token-plan/qwen3.8-max` (семейство Qwen, Alibaba Token
Plan, internal). Автор документа — DeepSeek V4.1 Flash (семейство DeepSeek);
ревьюер — модель другого семейства и не ниже класса автора, независимость по
правилу владельца 2026-11-28 соблюдена. Основания: HEAD `fbfc64bf` ветки
`main`, текст `specs/029-polls/plan.md` (untracked, восстановлен), фактический
код `backend/apps/polls/**`, шаблоны `backend/templates/polls/*`, статика
`backend/static/polls/*`, тесты `backend/tests/test_polls_*.py` и
`backend/tests/e2e/test_t29_polls.py`, принятая приёмка
`specs/029-polls/acceptance.md` (коммит `621922a6`) и ревью
`docs/reviews/ACCEPT-029.md`, `CODE-029-stage1/2/3.md`. Отпечаток переснят
`python3 tools/sdd.py отпечаток` — `sha256:c4b2bbe9…`; он же в `основан_на`
TASKS-029 — цепочка PLAN → TASKS цела; `основан_на` самого плана
(`SPEC-029 sha256:cc2a3f78…`) равен текущему отпечатку SPEC-029 — цепочка
SPEC → PLAN цела. Ревьюер не менял код и проверяемый документ.

## Вердикт

**Годен к подписи. Блокеров нет.**

Контракты плана совпадают с фактическим кодом принятого среза построчно;
дополнения срезов 045 (`feedback_item`, `feedback.manage`) и 047
(`notifications.feedback_poll_started`) честно аннотированы как позднейшие и
не смешиваются с исходным объёмом 029.

## Сверка контрактов с кодом

| Раздел плана | Факт | Статус |
|---|---|---|
| Технический контекст: приложение, маршруты, миграции `0001`/`0002`, оговорка про `feedback_item` (045) | `settings.py:59`, `config/urls.py:17–18`, `migrations/0001_initial.py`, `0002_vote_question_index.py`, `0003_polloption_feedback.py` (срез 045) | ✅ |
| `create.py`: `PollError(ValueError)` с `field`, пределы 200/300/200, 1–10, 2–10, `casefold()`, `moscow_today()`, транзакция, `audit.record("poll.created", …)` без текстов, оговорка про вызов уведомлений 047 | `services/create.py:9–93` — совпадает, включая `notifications.feedback_poll_started(poll, author)` после транзакции (строка 92) | ✅ |
| `listing.py`: `rows()`, один запрос, `Count("questions")`, `Case(When(ends_at__lt=today…))`, порядок `("ended", "-created_at", "-pk")` | `services/listing.py:8–14` — дословно | ✅ |
| `vote.py`: `is_open`, `has_voted`, `vote` (все вопросы, принадлежность, одиночный/множественный, `IntegrityError` → `VoteError`) | `services/vote.py:8–48` — совпадает | ✅ |
| `results.py`: prefetch, два агрегата, `round(number * 100 / total)`, имена отдельным запросом только в `NAMED`, ≤ 7 запросов | `services/results.py:7–40`; `test_polls_results.py::test_results_query_budget` (`<= 7`) | ✅ |
| Представления: `list_page` (`can_create`, оговорка 045), `new` (`require_any_permission`, `q<N>_text/multiple/option`, `data-datefield`, `picker_month`, flash «Опрос создан.»), `detail` (404, `voted`/`open_now`), `cast_vote` (`q_<id>`, flash, редирект) | `views.py:33–92` — совпадает, включая тексты flash-сообщений | ✅ |
| Меню: `{"permissions": (), "url": "/polls/", "title": "Опросы", "icon": "icons/polls.html", "order": 9, "visible": lambda user: True}` | `menu.py:4–6` — дословно; `templates/icons/polls.html` существует | ✅ |
| CSS/JS внешние, без inline и `eval` | `polls.css` (медиа-запрос), `polls.js` (IIFE, `"use strict"`, без `eval`), `new.html:78` — единственный `<script defer src=…>` | ✅ |
| Тесты: 6 файлов + E2E (3 сценария × 4 браузера) | Файлы на месте; 23 юнит/страничных теста зелены в ВМ; E2E — 3 теста; браузерный проход 3/3 × 4 — в приёмке и `REV-ACCEPT-029` | ✅ |
| Этапы и диапазоны задач (T-29001…06, 07…12, 13…18, 30…33) | Совпадают с `specs/029-polls/tasks.md` | ✅ |
| Инварианты конституции | Все восемь строк таблицы подтверждены кодом/тестами (см. также REV-SPEC-029) | ✅ |

## Таблица находок

| № | Критичность | Где | Суть | Рекомендация |
|---|---|---|---|---|
| 1 | низкая | «Тесты и приёмка», строка 142–145 | Ссылка `crm-work/slice029/full.log` (5981 passed, 3 deselected) — файл отсутствует в рабочем дереве и никогда не коммитился; цифры сегодня подтверждаются только верификацией в `REV-ACCEPT-029` (сверил `full.log:100` на 2026-12-06) и committed-приёмкой | Принять цифры по вторичной верификации `REV-ACCEPT-029`; при наличии резервных копий артефактов `crm-work/slice029/` — восстановить. Не блокирует |
| 2 | инфо | «CSS/JS» | «медиа-запрос 360 px» — фактически `@media (max-width: 575.98px)` (брейкпоинт Bootstrap sm, покрывает 360 px); формулировка согласуется с `CODE-029-stage2` («360 px — polls.css:5-7») | Нет; при желании можно уточнить до фактического breakpoint |
| 3 | инфо | «Модель данных», п. 3 | Индексы `(question, order)` и `(feedback_item)` перечислены в одном пункте; `(feedback_item)` физически добавлен миграцией `0003` среза 045 (в пункте это оговорено фразой «добавлена срезом 045», имя файла миграции не названо) | Нет |
| 4 | инфо | frontmatter | `зависит_от`: CONST, ADR-0028, SPEC-029, TGT-ARCH, TGT-NFR — все существуют; ADR-0028 и SPEC-029 сейчас черновики, поэтому утверждение плана возможно только после их подписания | Порядок: ADR-0028 → SPEC-029 → PLAN-029 → TASKS-029 |

## Ворота и тесты

- `python3 tools/sdd.py проверить` — **ошибок: 0** (единственное предупреждение
  не связано с 029: `CODE-025-stage1.md:412`).
- `python3 -m unittest discover -s tools -p "test_*.py"` — 176 тестов, OK.
- Целевой прогон в ВМ (стенд на `main`): 6 файлов тестов опросов —
  **23 passed** (61.31 с).
