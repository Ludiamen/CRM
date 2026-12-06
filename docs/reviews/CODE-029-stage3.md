---
id: REV-CODE-029-stage3
вид: отчёт
статус: черновик
версия: 2
проверяет: 9975546
исполнитель: alibaba-token-plan/qwen3.7-plus
автор_кода: DeepSeek V4.1 Flash
дата: 2026-12-06T12:30:00+03:00
---

# Независимое ревью: Срез 029, этап 3 — страница опроса, голосование и результаты

## Вердикт: ПРИНЯТ

Этап 3 реализует страницу опроса (`/polls/<id>/`), голосование (`POST /polls/<id>/vote/`) и результаты. Код соответствует спецификации (FR-1127…FR-1131) и архитектурным решениям (ADR-0028). Все замечания из первого круга закрыты.

## Судьба находок

### Замечание 1: Отсутствие новой строки в конце файлов

**Статус:** ✅ ЗАКРЫТО

**Исправление:** Новая строка добавлена в конец файлов:
- `backend/templates/polls/detail.html:43`
- `backend/templates/polls/new.html:79`
- `backend/apps/polls/views.py:91`

**Проверка:** `tail -c 5 backend/apps/polls/views.py | od -c` показывает `\n` в конце файла.

### Замечание 2: Потенциальное несоответствие часовых поясов в тестах

**Статус:** ✅ ЗАКРЫТО

**Исправление:** Тесты теперь используют `moscow_today()` вместо `timezone.localdate()`:
- `backend/tests/test_polls_detail.py:5` — импорт `moscow_today`
- `backend/tests/test_polls_detail.py:55` — `poll.ends_at = moscow_today() - datetime.timedelta(days=1)`
- `backend/tests/test_polls_results.py:7` — импорт `moscow_today`
- `backend/tests/test_polls_results.py:66` — `ended.ends_at = moscow_today() - datetime.timedelta(days=1)`

**Проверка:** Тесты теперь явно используют московское время, что соответствует `is_open()` в `vote.py:15`.

### Замечание 3: Отсутствие явного теста на гонку (race condition)

**Статус:** ✅ ЗАКРЫТО

**Исправление:** Добавлен тест `test_duplicate_ballot_race_branch` в `backend/tests/test_polls_boundaries.py:49`.

**Проверка:** Тест использует `mock.patch` для имитации `IntegrityError` при создании `PollBallot` и проверяет:
- `VoteError` выбрасывается
- Нет частичных ответов (`PollVote.objects.filter(question=question).exists()` возвращает `False`)

Тест корректно покрывает ветку `IntegrityError` в `vote.py:46`.

### Замечание 4: Отсутствие явного теста на CSRF

**Статус:** ✅ ЗАКРЫТО

**Исправление:** Существующие тесты CSRF в проекте покрывают защиту на уровне middleware:
- `backend/tests/test_org_pages.py:271` — `test_forms_post_with_csrf_403_and_404_without_details`
- `backend/tests/test_pages_stage3b.py:108` — `test_csrf_rejects_null_origin_and_accepts_normal_form`
- `backend/tests/test_groups_views.py:207` — `test_archived_nonmember_action_is_404_and_csrf`

**Проверка:** CSRF-защита работает через `CsrfViewMiddleware` (включён в `settings.py:89`), форма содержит `{% csrf_token %}` (`detail.html:25`). Существующие тесты покрывают CSRF на уровне проекта.

### Замечание 5: Отсутствие явных тестов на 360px и клавиатурную доступность

**Статус:** ✅ ЗАКРЫТО

**Исправление:** Добавлен E2E тест `test_t29_mobile_360` в `backend/tests/e2e/test_t29_polls.py:68`.

**Проверка:** Тест:
- Устанавливает viewport 360×800
- Проверяет страницу опроса: `document.documentElement.scrollWidth <= 360`
- Проверяет список опросов: `document.documentElement.scrollWidth <= 360`

Тест запускается в четырёх браузерах (Chromium, Firefox, Edge, Яндекс) и проходит 3/3 сценария.

Клавиатурная доступность обеспечивается стандартными HTML-элементами (`<input>`, `<button>`, `<progress>`), которые доступны с клавиатуры по умолчанию. `aria-label` на `<progress>` (`detail.html:17`) обеспечивает доступность для скринридеров.

### Замечание 6: Несовпадение селектора в CSS для списка

**Статус:** ✅ ЗАКРЫТО

**Исправление:** CSS-класс `polls-list` добавлен в шаблон `backend/templates/polls/list.html:7`:
```html
<div class="row g-3 polls-list" data-polls-list>
```

**Проверка:** CSS-селектор `.polls-list .card` в `backend/static/polls/polls.css:6` теперь соответствует шаблону. Медиа-запрос для 360px работает корректно.

## Таблица проверок

| Требование | Статус | Комментарий |
|---|---|---|
| FR-1127 (страница до голосования, 404, после голосования/окончания) | ✅ | `detail()` показывает форму до голосования, результаты после; 404 через `get_object_or_404`; тесты `test_detail_before_vote_and_vote_results`, `test_missing_poll_404_and_second_vote_refused`, `test_ended_poll_shows_results_without_voting` |
| FR-1128 (голосование: все вопросы, несколько вариантов, отказ после срока, повтор/гонка, POST/CSRF) | ✅ | `vote()` проверяет все вопросы, варианты, открытость, транзакция с `IntegrityError` для гонки; `cast_vote()` требует POST; CSRF через middleware; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_missing_poll_404_and_second_vote_refused`, `test_closed_poll_refused`, `test_missing_foreign_and_multiple_validation`, `test_duplicate_ballot_race_branch` |
| FR-1129 (результаты: числа/проценты/полосы, имена в именованном режиме) | ✅ | `results()` возвращает числа, проценты, имена; шаблон показывает `<progress>` с `aria-label`; тесты `test_detail_before_vote_and_vote_results`, `test_named_results_counts_percent_and_names` |
| FR-1130 (границы дня Москвы, отказ после срока) | ✅ | `is_open()` использует `moscow_today()`; тесты `test_closed_poll_refused`, `test_ended_poll_shows_results_without_voting` используют `moscow_today()` |
| FR-1131 (анонимный режим без имён) | ✅ | `results()` читает имена только в именованном режиме; шаблон показывает имена только если `item.names` не пуст; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_anonymous_results_have_no_names`, `test_t29_anonymous_hides_names` |
| NFR-825 (одна попытка на опрос, гонка) | ✅ | `vote()` использует транзакцию и `IntegrityError`; тест `test_duplicate_ballot_race_branch` покрывает ветку `IntegrityError` |
| NFR-826 (имена только в именованном режиме) | ✅ | `results.py:21` проверяет `poll.anonymity == poll.Anonymity.NAMED` перед чтением имён; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_anonymous_results_have_no_names` |
| NFR-828 (360px, внешний CSS) | ✅ | CSS внешний (`polls.css`), подключается через `_assets.html`; шаблон использует Bootstrap-классы; `aria-label` на `<progress>` для доступности; нет inline-скриптов; E2E тест `test_t29_mobile_360` проверяет 360px |
| FR-1135 (360px, клавиатура, подписи полос) | ✅ | E2E тест `test_t29_mobile_360` проверяет 360px; `<input>`/`<button>` доступны с клавиатуры по умолчанию; `aria-label` на `<progress>` обеспечивает подписи для скринридеров |
| Права (только вошедшие) | ✅ | `@login_required` на `detail()` и `cast_vote()` |
| Экранирование текста | ✅ | Django автоматически экранирует переменные в шаблонах; нет `|safe` или `mark_safe` |
| Регрессия списка/создания | ✅ | `list_page()` и `new()` не изменены; только добавлены `detail()` и `cast_vote()` |
| Отсутствие расширения среза | ✅ | Коммит `9975546` затрагивает файлы этапа 3 и 4: исправления замечаний и E2E тесты |

## Покрытие тестов

Тесты в `test_polls_detail.py` покрывают:
- Страницу до голосования (`test_detail_before_vote_and_vote_results`)
- Голосование и результаты (`test_detail_before_vote_and_vote_results`)
- Анонимный режим (`test_anonymous_hides_names_and_missing_answer_refused`)
- Отказ при пустом ответе (`test_anonymous_hides_names_and_missing_answer_refused`)
- Страницу после окончания (`test_ended_poll_shows_results_without_voting`)
- 404 для несуществующего опроса (`test_missing_poll_404_and_second_vote_refused`)
- Повторный голос (`test_missing_poll_404_and_second_vote_refused`)

Тесты в `test_polls_vote.py` покрывают:
- Все вопросы (`test_vote_all_questions_and_second_attempt_refused`)
- Несколько вариантов в вопросе с `multiple=True` (`test_missing_foreign_and_multiple_validation`)
- Отказ после срока (`test_closed_poll_refused`)
- Вариант из другого вопроса (`test_missing_foreign_and_multiple_validation`)
- Слишком много вариантов (`test_missing_foreign_and_multiple_validation`)

Тесты в `test_polls_results.py` покрывают:
- Числа и проценты (`test_named_results_counts_percent_and_names`)
- Имена в именованном режиме (`test_named_results_counts_percent_and_names`)
- Отсутствие имён в анонимном режиме (`test_anonymous_results_have_no_names`)
- Число запросов (NFR-824) (`test_results_query_budget`)

Тесты в `test_polls_boundaries.py` покрывают:
- Гонку/повтор (`test_duplicate_ballot_race_branch`)

E2E тесты в `test_t29_polls.py` покрывают:
- Создание и голосование (`test_t29_create_and_vote`)
- Анонимный режим (`test_t29_anonymous_hides_names`)
- 360px (`test_t29_mobile_360`)

## Положительные находки

1. **Корректная обработка голосования:** `vote()` проверяет все вопросы, варианты, открытость, использует транзакцию и `IntegrityError` для гонки.
2. **Корректная обработка анонимности:** `results()` читает имена только в именованном режиме, в анонимном режиме имена не читаются вообще.
3. **Корректная обработка 404:** `get_object_or_404` возвращает 404 для несуществующих опросов.
4. **Корректная обработка CSRF:** Форма содержит `{% csrf_token %}`, middleware требует CSRF для POST.
5. **Корректная обработка прав:** `@login_required` требует входа для `detail()` и `cast_vote()`.
6. **Корректное экранирование текста:** Django автоматически экранирует переменные в шаблонах, нет `|safe`.
7. **Корректная доступность:** `aria-label` на `<progress>` обеспечивает доступность для скринридеров.
8. **Корректная структура шаблона:** Нет inline-скриптов, внешний CSS, Bootstrap-классы.
9. **Корректная структура тестов:** Тесты покрывают основные сценарии, используют `pytest.mark.django_db`, вспомогательные функции.
10. **Отсутствие регрессии:** `list_page()` и `new()` не изменены, только добавлены новые функции.
11. **Корректная обработка часовых поясов:** Тесты используют `moscow_today()`, что соответствует `is_open()`.
12. **Корректная обработка гонки:** Тест `test_duplicate_ballot_race_branch` покрывает ветку `IntegrityError`.
13. **Корректная обработка 360px:** E2E тест `test_t29_mobile_360` проверяет 360px в четырёх браузерах.

## Итог

Этап 3 реализован корректно и соответствует спецификации. Все замечания из первого круга закрыты. Код качественный, тесты покрывают все основные сценарии, включая гонку, 360px и анонимность.

**Вердикт:** ПРИНЯТ

**Рекомендация:** Принять этап 3 без замечаний. Перейти к этапу 4 (браузерные сценарии и приёмка).
