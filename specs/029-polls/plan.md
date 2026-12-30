---
id: PLAN-029
вид: план
статус: утверждён
версия: 1
зависит_от: CONST, ADR-0028, SPEC-029, TGT-ARCH, TGT-NFR
основан_на: SPEC-029 sha256:cc2a3f78d3469042222cfbc44281e88b8fb5066e7c75c565bd25f7a7deae2a36
подпись: Максим | 2026-12-30T11:23+03:00 | sha256:c4b2bbe9346e614e4c79638ccc9c4a858a4aa04e8aaa9b1d31b0221030a9dfab
---

# План среза 029: опросы

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | отдельное приложение `apps.polls`; не импортирует `feed`, `tasks`, `org`, `servicedesk`; ядро не импортирует `polls` | нет |
| права и минимум доступа | просмотр и голосование — только вошедшим; создание — `feed.moderate` (403 без права) | нет |
| аудит-изменений | событие `poll.created` без текстов; голоса не журналируются | нет |
| пдн-152фз | имена голосовавших только в именованном режиме; в анонимном не читаются | нет |
| секреты-вне-кода | секретов и новых переменных окружения нет | нет |
| sql-только-параметры | только ORM, без сырого SQL | нет |
| тест-на-требование | FR-1123…1136 и NFR-824…830 закрыты тестами/артефактами; NFR-827 — backlog | нет |
| стек | Django 5.2, PostgreSQL, Bootstrap, существующие средства; новых библиотек нет | нет |

## Технический контекст

- Приложение `apps.polls` добавлено в `INSTALLED_APPS`, маршруты
  подключены в `config/urls.py`; модели — `backend/apps/polls/models.py`,
  миграции — `polls 0001_initial` и `0002_vote_question_index` (индекс
  `question` в `PollVote`; связь `feedback_item` добавлена позже срезом 045).
- Службы: `services/create.py` (`create_poll`, `PollError`, пределы),
  `services/listing.py` (`rows`), `services/vote.py` (`vote`, `is_open`,
  `has_voted`, `VoteError`), `services/results.py` (`results`).
- Страницы: `views.py` (`list_page`, `new`, `detail`, `cast_vote`),
  `urls.py`, шаблоны `templates/polls/{list,new,detail}.html`, внешние
  `static/polls/polls.css` и `polls.js`.
- Меню: `backend/apps/polls/menu.py` (order 9, `permissions: ()`), точка
  `menu_items`; журнал: `audit.record("poll.created", ...)`.
- Существующие опоры: `apps.core.widgets.moscow_today/parse_date`, портальный
  виджет даты, `require_permission`, `render_page`, `flash`, Bootstrap.
- Тесты: `test_polls_create.py`, `test_polls_pages.py`,
  `test_polls_detail.py`, `test_polls_vote.py`, `test_polls_results.py`,
  `test_polls_boundaries.py`; E2E `tests/e2e/test_t29_polls.py`.

## Модель данных

Миграция `polls 0001_initial` (пять таблиц, `default_permissions = ()`):

1. `Poll` — автор (`PROTECT`), название (до 200), режим анонимности
   (`named`/`anonymous`, CheckConstraint), необязательная дата окончания,
   `created_at`; индекс `(ends_at, -created_at)`.
2. `PollQuestion` — опрос (`CASCADE`), текст (до 300), `multiple`, порядок;
   индекс `(poll, order)`.
3. `PollOption` — вопрос (`CASCADE`), текст (до 200), порядок, необязательная
   связь `feedback_item` (`SET_NULL`, добавлена срезом 045); индексы
   `(question, order)` и `(feedback_item)`.
4. `PollBallot` — опрос (`CASCADE`), сотрудник (`CASCADE`), `created_at`;
   `UniqueConstraint(poll, user)`.
5. `PollVote` — попытка (`CASCADE`), вопрос, вариант; уникальность
   `(ballot, question, option)`, индексы `(question, option)` и `(question)`
   (миграция `0002`).

Миграция обратима; каскады проверяются тестом; удаление автора запрещено.

## Контракты

### `apps.polls.services.create`

- `PollError(ValueError)` с `field`.
- `create_poll(author, *, title, anonymity, ends_at=None, questions=()) -> Poll`:
  - название обрезается, не пустое, ≤ 200; `anonymity` в
    `Poll.Anonymity.values`; дата `ends_at` — `None`/пусто или дата не
    раньше `moscow_today()` по Москве; ошибки — `PollError` с `field`;
  - вопросы: 1–10; текст ≤ 300; варианты 2–10, не пустые, ≤ 200, без
    повторов с `casefold()`; `multiple` — bool; у варианта может быть
    `feedback_item_id` (для формы из обращений среза 045);
  - одна транзакция: `Poll`, `PollQuestion`, `PollOption.bulk_create`;
    `audit.record("poll.created", object_type="polls.poll", object_id=poll.pk,
    after={"title", "anonymity", "questions": len(prepared)})` без текстов;
  - после транзакции — вызов уведомлений среза 047 (в исходном 029 его не
    было; текущий код вызывает `notifications.feedback_poll_started`).

### `apps.polls.services.listing`

- `rows() -> list[Poll]`: один запрос с `Count("questions")` и аннотацией
  `ended` (`Case(When(ends_at__lt=today, then=1), default=0)`); порядок
  `("ended", "-created_at", "-pk")`.

### `apps.polls.services.vote`

- `is_open(poll)`: `ends_at is None or moscow_today() <= ends_at`.
- `has_voted(poll, user)`: наличие `PollBallot`.
- `vote(poll, user, answers) -> PollBallot`: проверка открытости; для каждого
  вопроса — непустой выбор, все варианты принадлежат вопросу; для одиночного
  — ровно один вариант, для `multiple` — не больше числа вариантов; ошибки —
  `VoteError`; транзакция создаёт `PollBallot` и `PollVote.bulk_create`;
  `IntegrityError` (повтор/гонка) → `VoteError` без частичных ответов.

### `apps.polls.services.results`

- `results(poll, viewer) -> list[dict]`: вопросы с вариантами (prefetch);
  агрегаты двумя запросами (`Count` по вопросу-варианту и
  `Count("ballot_id", distinct=True)` по вопросу); проценты
  `round(number * 100 / total)`; имена — только при
  `poll.anonymity == Poll.Anonymity.NAMED` отдельным запросом; в анонимном
  режиме `names` пуст и имена не читаются. Число запросов — не более 7.

### Представления и шаблоны

- `list_page` (`/polls/`, `login_required`, GET): `listing.rows()`,
  `open_now` по `moscow_today()`, `can_create` при наличии `feed.moderate`
  (срез 045 добавил также `feedback.manage`), шаблон `polls/list.html`.
- `new` (`/polls/new/`, `require_any_permission("feed.moderate",
  "feedback.manage")`, GET/POST): разбор `q<N>_text`, `q<N>_multiple`,
  `q<N>_option`; ошибки сохраняют ввод; дата — портальный виджет
  (`data-datefield`), `picker_month`; успех — редирект на `/polls/<id>/` и
  flash «Опрос создан.».
- `detail` (`/polls/<id>/`, `login_required`, GET): 404 для отсутствующего;
  `voted = has_voted`, `open_now`; результаты показываются, если сотрудник
  уже голосовал или опрос закрыт; иначе форма голосования; шаблон
  `polls/detail.html` с `<progress aria-label>` и именами только в
  именованном режиме.
- `cast_vote` (`/polls/<id>/vote/`, `login_required`, POST): собирает ответы
  `q_<question_id>` и вызывает `vote`; ошибки — flash, редирект на страницу
  опроса.
- Меню `menu_items`: `{"permissions": (), "url": "/polls/", "title":
  "Опросы", "icon": "icons/polls.html", "order": 9, "visible": lambda user:
  True}`.
- CSS/JS: внешние `polls.css` (в том числе медиа-запрос 360 px) и `polls.js`
  (динамические строки вопросов/вариантов, без inline-скриптов и `eval`).

## Тесты и приёмка

- Модульные и страничные: `test_polls_create.py` (создание, пределы,
  журнал), `test_polls_pages.py` (меню, права, форма, порядок списка,
  виджет даты), `test_polls_detail.py` (страница, голосование, анонимность,
  срок, 404), `test_polls_vote.py` (все вопросы, валидация, срок),
  `test_polls_results.py` (числа/проценты/имена, запросы, список),
  `test_polls_boundaries.py` (импорты, каскады, обратимость, гонка).
- E2E `backend/tests/e2e/test_t29_polls.py` — три сценария (создание и
  голосование, анонимность, 360 px) в четырёх браузерах.
- Полный прогон среза: `crm-work/slice029/full.log` — 5981 passed,
  3 deselected; приёмка — `specs/029-polls/acceptance.md`, ревью
  `docs/reviews/ACCEPT-029.md` («Принято»); отдельный замер NFR-827 —
  backlog.

## Этапы

1. Приложение, модели, миграции `0001`/`0002`, службы создания, списка,
   голосования и результатов, тесты служб и границ (T-29001…T-29006).
2. Страницы списка и создания, меню order 9, шаблоны, внешние CSS/JS, журнал
   и точные списки (T-29007…T-29012).
3. Страница опроса, голосование, результаты, анонимность, срок (T-29013…
   T-29018).
4. E2E-сценарии в четырёх браузерах, браузерный проход, полный прогон и
   приёмка (T-29030…T-29033).
