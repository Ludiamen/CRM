---
id: CODE-045-stage4
вид: отчёт
статус: черновик
версия: 1
дата: 2026-12-26
исполнитель: alibaba-token-plan/qwen3.8-flash
проверяет: HEAD b3f6eb05 (ветка slice/045-feedback; T-45014…T-45016)
---

# Ревью кода этапа 4 среза 045 — опросы по предложениям

Проверяющий — `alibaba-token-plan/qwen3.8-flash` (семейство Qwen), не автор кода.
Основания: SPEC-045 (FR-1308, FR-1309, FR-1312), PLAN-045, TASKS-045 этап 4.
Проверено по коду `backend/apps/feedback/services/polls.py`, `views.py`,
`backend/templates/feedback/poll_form.html`, `backend/apps/polls/**` (диф `e52f566b`),
тестам `test_feedback_polls.py` и регрессии `test_polls_pages.py`. Секретов нет (`***`).

## Вердикт

**Блокеров нет — годен.** Выбор 2…10, создание одного вопроса со связанными
вариантами через существующую службу, взаимные ссылки и обратная совместимость
`polls` реализованы и закрыты тестами; `/polls/new/` открывается любым из двух прав.

## Таблица находок

| № | Где | Суть | Вердикт |
|---|-----|------|---------|
| 1 | `services/polls.py:11-32` | `parse_ids` — только цифры, дедупликация с сохранением порядка; `selected_items` — отказ при <2 или >10 (`selection_count`) и при несуществующих id (`selection_missing`); доступ к странице под `@require_permission("feedback.manage")` (`views.py:246-248`) | верно |
| 2 | `services/polls.py:35-45`, `views.py:246-290` | `POST /feedback/polls/new/` собирает ровно один вопрос (`multiple=False`, текст с дефолтом) и варианты по позициям выбранных обращений (пустая правка варианта → заголовок обращения), создаёт через `polls.services.create.create_poll` — сроки/анонимность/один голос/результаты после завершения проверяются существующей службой (`_ends`, `Anonymity`, лимиты 2…10 вариантов); ошибки `PollError`/`FeedbackError` возвращают форму с `data-feedback-poll-error`, опрос не создаётся (тест: `Poll.objects.count() == 0`) | верно |
| 3 | `backend/apps/polls/services/create.py:44-69,84-88` (диф) | Обратная совместимость: элементы `options` принимаются как строка (прежний путь `/polls/new/`, `_posted_questions` не менялся) и как dict с `feedback_item_id`; проверка дублей и лимиты сохранены; `bulk_create` пишет `feedback_item_id=None` для ручных — старые опросы и голоса не затронуты; сигнатура `create_poll` не изменилась ✓ | верно |
| 4 | `backend/apps/polls/views.py:41,44`, `core/services/permissions.py:182-192` | `/polls/new/` — `require_any_permission("feed.moderate","feedback.manage")`, кнопка в списке — `has_any_permission`; поведение прежнего права сохранено; тесты: `feedback.manage` → 200, `feed.moderate` → 200, обычный → 403 (`test_feedback_polls.py:78-89`, `test_feedback_role.py:39-47`) | верно |
| 5 | `backend/templates/feedback/poll_form.html:7-46`, `list.html:41-53`, `backlog.html:28-40` | Форма с предзаполненными вариантами, скрытые `ids`, GET-форма выбора из списка/очереди (checkbox `form="feedback-poll-select-form"`); при выходе за пределы — форма с подсказкой и ссылкой на очередь | верно |
| 6 | `backend/templates/polls/detail.html:16,34`, `backend/templates/feedback/item.html:73-79` | Взаимные ссылки: в результатах и в форме голосования — «К обращению» при наличии `feedback_item` (prefetch `options__feedback_item` в `views.py:76` и `services/results.py:13` — без N+1); в карточке обращения — список связанных опросов через related `poll_options` (prefetched) ✓; старые опросы без связи не показывают ссылок ✓ | верно |
| 7 | `models.py:50-51` + `polls/migrations/0003` + `test_feedback_polls.py:94-103` | Удаление обращения → `SET_NULL`: текст варианта и голоса остаются, ссылка гаснет — покрыто тестом | верно |
| 8 | `test_feedback_polls.py:22-36` | Точные пределы: 0, 1 и 11 id → форма с ошибкой `data-feedback-poll-error`; 2 корректных → форма с вариантами «Идея А/Б» без «Идея В»; несуществующие id → отказ | верно |
| 9 | Регрессия `polls` | Диф этапа: `polls/views.py` — 4 строки (декоратор, `can_create`, два prefetch), `results.py` 1 строка, `create.py` расширение; `test_polls_*` в коммитах среза не ослаблены (`test_polls_pages.py` — без правок логики ожиданий) | верно (прогон — уровень приёмки) |
| 10 | `services/polls.py:39-41` | Сопоставление «id ↔ текст варианта» позиционное: при переупорядоченном вручную POST пары `option[i]↔ids[i]` могут разойтись (тексты присваиваются не тем обращениям). Данные остаются валидными, связь не ломается; UI поля не перемешивает | замечание (можно передавать `option-<id>`) |
| 11 | `views.py:271-275` | В `create_from_items` id передаются дважды (`values=...` и предварительно загруженные `selected`) — повторная валидация внутри службы; безвредно | косметика |

## Вывод

Этап 4 соответствует FR-1308/1309/1312: опрос из 2…10 обращений создаётся одним
вопросом со связанными вариантами через существующую службу опросов, пределы и
ошибки — у формы, ручные опросы и старые голоса не затронуты, `SET_NULL`
проверен, `/polls/new/` открывается и по `feedback.manage`, и по прежнему
`feed.moderate`, взаимные ссылки в результатах и карточке на месте. Блокеров нет;
замечания № 10–11 — по желанию.

## Что не проверялось и почему

- Фактический прогон `test_polls_*` и `test_feedback_polls.py` — нет Django/Docker
  на машине ревьюера; проверка по коду/дифам.
- Голосование/результы на стенде и браузерный сценарий 4 — T-45022 (этап 6).
- Уведомления о старте опроса — вне MVP по SPEC («Вне рамок»).
