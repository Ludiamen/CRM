---
id: REV-CODE-029-stage2
вид: отчёт
статус: черновик
версия: 2
проверяет: 152f120
исполнитель: alibaba-token-plan/qwen3.7-plus
модель_автора: DeepSeek V4.1 Flash
дата: 2026-12-06
---

# Ревью этапа 2 среза 029: список и создание опроса

Коммит `152f120` добавляет страницы списка (`/polls/`) и создания (`/polls/new/`) опросов, меню, динамическую форму вопросов/вариантов, журнал создания и тесты страниц.

## Вердикт

**Требует доработки.** Критическое нарушение: не обновлены точные тесты числа пунктов меню (31 → 32), что приведёт к падению минимум трёх тестов. Есть умеренные замечания по покрытию тестами и документации отклонений.

## Таблица находок

| № | Серьёзность | Файл:строка | Требование | Описание |
|---|---|---|---|---|
| 1 | **Критическая** | `backend/tests/test_tasks_deploy.py:297` | FR-1133, план | `assert len(menu) == 31` — не обновлено до 32. Тест упадёт. |
| 2 | **Критическая** | `backend/tests/test_instructions_deploy.py:214` | FR-1133, план | `assert len(permissions.menu_for(admin)) == 31` — не обновлено до 32. |
| 3 | **Критическая** | `backend/tests/test_tasks_core_changes.py:301` | FR-1133, план | `assert len(full_menu) == 31` — не обновлено до 32. |
| 4 | **Критическая** | `backend/tests/test_tasks_core_changes.py:310` | FR-1133, план | `assert len(menu) == 27` — не обновлено до 28 (меню без задач). |
| 5 | Умеренная | `backend/tests/test_polls_pages.py` | FR-1126 | Нет теста порядка списка: активные выше завершённых, новые выше внутри группы. Созданы только проверки пустого списка и успешного создания. |
| 6 | Умеренная | `backend/tests/test_polls_pages.py:23-39` | FR-1132 | `test_create_page_permission_and_success` создаёт опрос через POST, но не проверяет событие `poll.created` в журнале. Проверка есть в `test_polls_create.py:19-28` (этап 1), но сквозной тест страницы должен подтверждать журнал. |
| 7 | Умеренная | `backend/templates/polls/new.html:23-24` | FR-1135, NFR-828 | Поле даты имеет `data-datefield-input`, но нет обёртки `[data-datefield]`, кнопки `[data-datefield-open]` и контейнера `[data-datefield-picker]`. Календарный виджет не инициализируется; работает только маска ввода. Паттерн встречается в других шаблонах (tasks, instructions), но план требует «портальный виджет даты». |
| 8 | Незначительная | `backend/apps/polls/migrations/0002_vote_question_index.py` | план | План (§ «Технический контекст») говорит: «Миграция `polls 0001`; других миграций нет.» Добавлена `0002` — индекс по `question` для `PollVote`. Обоснованно для агрегатов голосования, но не задокументировано в плане. |
| 9 | Незначительная | `backend/apps/polls/services/vote.py:34` | — | Упрощение условия: было `if len(set(chosen)) < 1 or (not question.multiple and len(set(chosen)) != 1)`, стало `if not question.multiple and len(set(chosen)) != 1`. Исправление избыточной проверки, но не упомянуто в коммите. |
| 10 | Незначительная | `backend/apps/polls/views.py`, `list.html`, `new.html`, `polls.js`, `models.py` | — | Отсутствует перевод строки в конце файлов (diff показывает `\ No newline at end of file`). |
| 11 | Незначительная | `backend/templates/polls/list.html:5,11,14`, `new.html:7,52` | — | Жёстко прописанные URL `/polls/`, `/polls/new/`, `/polls/{{ poll.pk }}/` вместо `{% url 'polls:list' %}` и `{% url 'polls:new' %}`. Усложняет сопровождение при изменении маршрутов. |

## Проверка по пунктам задания

### 1. Меню «Опросы» order 9, без права, всем вошедшим

**Выполнено.** `backend/apps/polls/menu.py:5-6`:
```python
{"permissions": (), "url": "/polls/", "title": "Опросы", "icon": "icons/polls.html",
 "order": 9, "visible": lambda user: True}
```
- `permissions: ()` — без права.
- `visible: lambda user: True` — всем вошедшим (предполагается, что меню фильтруется по аутентификации выше).
- `order: 9` — корректно.
- Иконка `icons/polls.html` существует.

**Точные тесты меню НЕ обновлены** (находки 1–4). План (§ «Проверка») явно требует: «меню 31 → 32 в тестах; тесты меню, приложений и развёртывания обновляются». Коммит не затрагивает `test_tasks_deploy.py`, `test_instructions_deploy.py`, `test_tasks_core_changes.py`.

### 2. `/polls/`: активные/завершённые, порядок, число вопросов, пустое состояние, кнопка создания

**Частично выполнено.**
- **Порядок:** `backend/apps/polls/services/listing.py:11-14` — `order_by("ended", "-created_at", "-pk")`, где `ended` — `Case(When(ends_at__lt=today, then=1), default=0)`. Активные (0) выше завершённых (1), внутри — новые выше. Корректно.
- **Число вопросов:** `annotate(question_count=Count("questions"))` — одним запросом, без N+1.
- **Пустое состояние:** `list.html:20-23` — `alert alert-info` с текстом «Опросов пока нет» и подсказкой для модератора.
- **Кнопка создания:** `list.html:5` — `{% if can_create %}` проверяет `feed.moderate` в `views.py:39`.

**Тесты:** `test_polls_pages.py:14-20` проверяет пустой список и отсутствие кнопки без права. **Нет теста порядка** (находка 5).

### 3. `/polls/new/`: 403 без права, динамические вопросы/варианты, Alpine/JS без inline, дата через виджет, ошибки сохраняют ввод, пределы

**Выполнено с замечаниями.**
- **403 без права:** `views.py:43` — декоратор `@require_permission("feed.moderate")`, который вызывает `PermissionDenied` (403) при отсутствии права (`permissions.py:175`). Тест `test_polls_pages.py:25` подтверждает.
- **Динамические вопросы/варианты:** `polls.js` — внешний файл, без inline-скриптов. Использует `<template>` и `insertAdjacentHTML` с числовыми индексами (без XSS).
- **Дата:** `new.html:23-24` — `data-datefield-input` включает маску ввода, но календарный виджет не подключён (находка 7).
- **Ошибки сохраняют ввод:** `views.py:47-50` — при `PollError` значения и вопросы передаются обратно в шаблон. `new.html:10,24,31` — `value="{{ values.title }}"`, `value="{{ values.ends_at }}"`, `value="{{ question.text }}"`. Тест `test_polls_pages.py:43-49` подтверждает.
- **Пределы:** `services/create.py:8-13` — константы `MAX_QUESTIONS=10`, `MIN_OPTIONS=2`, `MAX_OPTIONS=10`, `TITLE_LIMIT=200`, `QUESTION_LIMIT=300`, `OPTION_LIMIT=200`. Проверки в `_text`, `_questions`. Тест `test_polls_create.py:31-40` покрывает пределы.

### 4. Создание через форму: связь вопросов и вариантов, POST/CSRF, редирект, журнал

**Выполнено.**
- **Связь вопросов и вариантов:** `create.py:72-80` — в одной транзакции создаёт `Poll`, затем `PollQuestion` с `order`, затем `PollOption` с `order` через `bulk_create`.
- **POST/CSRF:** `new.html:7` — `<form method="post">` с `{% csrf_token %}`.
- **Редирект:** `views.py:54-56` — `HttpResponseRedirect(f"/polls/{poll.pk}/")` после успеха. Тест `test_polls_pages.py:35` подтверждает `status_code == 302`.
- **Журнал:** `create.py:81-82` — `audit.record("poll.created", ..., after={"title": ..., "anonymity": ..., "questions": ...})` без текстов. Тест `test_polls_create.py:26-28` подтверждает. **Но сквозной тест страницы не проверяет журнал** (находка 6).

### 5. 360 px/клавиатура/внешний CSS; нет XSS в текстах

**Выполнено.**
- **360 px:** `polls.css:5-7` — `@media (max-width: 575.98px) { .polls-list .card { width: 100%; } }`. Карточки используют Bootstrap `col-md-6 col-xl-4`, что адаптируется.
- **Клавиатура:** Форма использует стандартные `<input>`, `<select>`, `<button>` — доступны с клавиатуры. Варианты — `<input class="form-control">` с `name="q{{ i }}_option"`.
- **Внешний CSS:** `polls.css` подключён через `_assets.html:24` — `{% if '/polls/' in request.path %}<link rel="stylesheet" href="{% static 'polls/polls.css' %}">{% endif %}`. Нет встроенных `<style>`.
- **Нет inline-скриптов:** `polls.js` — внешний файл, подключён в `new.html:71` через `<script defer src="{% static 'polls/polls.js' %}"></script>`. Нет inline-кода.
- **Нет XSS:** Django auto-escaping включён по умолчанию. `{{ poll.title }}`, `{{ values.title }}`, `{{ question.text }}`, `{{ option }}`, `{{ error }}` — все экранируются. JS использует числовые индексы из `dataset.index` (серверное `forloop.counter0` или `Math.max(...used)` из DOM).

### 6. Тесты: покрывают ли FR-1124…1126/1133 и NFR-828; нет ли случайных

**Частично покрывают.**
- **FR-1124** (создание модератором, 403 без права): `test_polls_pages.py:23-39` — `test_create_page_permission_and_success` проверяет 403 для сотрудника и 200/302 для модератора. ✓
- **FR-1125** (ошибки у полей, сохранение ввода): `test_polls_pages.py:43-49` — `test_create_errors_keep_input` проверяет ошибку при пустом `title` и сохранение «В» в теле ответа. ✓
- **FR-1126** (порядок, пустой список): `test_polls_pages.py:14-20` — пустой список проверен. **Порядок не проверен** (находка 5). △
- **FR-1132** (журнал): `test_polls_create.py:19-28` (этап 1) проверяет `poll.created`. `test_polls_pages.py:23-39` создаёт опрос, но не проверяет журнал (находка 6). △
- **FR-1133** (меню order 9, кнопка по праву): `test_polls_pages.py:16-20` — проверяет `href="/polls/"` и `Опросы` в меню, отсутствие `data-polls-new` без права, наличие с правом. ✓ **Но точные тесты числа пунктов меню не обновлены** (находки 1–4).
- **NFR-828** (360 px, внешний CSS, виджет даты): CSS подключён, JS внешний. Виджет даты неполный (находка 7). △

**Случайных тестов нет.** Все тесты в `test_polls_pages.py` и `test_polls_boundaries.py` относятся к FR.

### 7. Регрессия меню/приложений; отсутствие расширения среза

**Регрессия не проверена.** Коммит не затрагивает `feed`, `tasks`, `org`, `servicedesk`, `instructions`. Тест `test_polls_boundaries.py:16-22` проверяет, что `polls` не импортирует forbidden-модули. ✓

**Расширение среза:** Коммит добавляет миграцию `0002_vote_question_index.py` (находка 8) и исправление `vote.py:34` (находка 9), что не указано в плане этапа 2. План (§ «Технический контекст») говорит: «Миграция `polls 0001`; других миграций нет.» Это не расширение функциональности, но отклонение от документации.

## Рекомендации

1. **Обновить точные тесты меню** (критическая, блокирует приёмку):
   - `test_tasks_deploy.py:297` — `len(menu) == 32`.
   - `test_instructions_deploy.py:214` — `len(permissions.menu_for(admin)) == 32`.
   - `test_tasks_core_changes.py:301` — `len(full_menu) == 32`.
   - `test_tasks_core_changes.py:310` — `len(menu) == 28`.

2. **Добавить тест порядка списка** (FR-1126): создать два опроса (активный и завершённый), проверить, что активный выше.

3. **Добавить проверку журнала в сквозной тест страницы** (FR-1132): после `POST /polls/new/` проверить `AuditEvent.objects.get(action="poll.created")`.

4. **Документировать отклонения** (миграция `0002`, исправление `vote.py`) в коммите или плане.

5. **Добавить перевод строки** в конец файлов (`views.py`, `list.html`, `new.html`, `polls.js`, `models.py`).

6. **Рассмотреть использование `{% url %}`** вместо жёстких URL для сопровождаемости.

## Итого

Этап 2 реализует список и создание опросов корректно по функциональности, но **критическое нарушение** — не обновлены точные тесты числа пунктов меню (31 → 32), что приведёт к падению минимум трёх тестов. Требуется доработка перед приёмкой.
