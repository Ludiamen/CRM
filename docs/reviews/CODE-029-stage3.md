---
id: REV-CODE-029-stage3
вид: отчёт
статус: черновик
версия: 2
проверяет: 8c8777d
исполнитель: alibaba-token-plan/qwen3.7-plus
автор_кода: DeepSeek V4.1 Flash
дата: 2026-12-06T12:00:00+03:00
---

# Независимое ревью: Срез 029, этап 3 — страница опроса, голосование и результаты

## Вердикт: ПРИНЯТ С ЗАМЕЧАНИЯМИ

Этап 3 реализует страницу опроса (`/polls/<id>/`), голосование (`POST /polls/<id>/vote/`) и результаты. Код соответствует спецификации (FR-1127…FR-1131) и архитектурным решениям (ADR-0028). Тесты покрывают основные сценарии. Есть незначительные замечания, не блокирующие приёмку.

## Талица проверок

| Требование | Статус | Комментарий |
|---|---|---|
| FR-1127 (страница до голосования, 404, после голосования/окончания) | ✅ | `detail()` показывает форму до голосования, результаты после; 404 через `get_object_or_404`; тесты `test_detail_before_vote_and_vote_results`, `test_missing_poll_404_and_second_vote_refused`, `test_ended_poll_shows_results_without_voting` |
| FR-1128 (голосование: все вопросы, несколько вариантов, отказ после срока, повтор/гонка, POST/CSRF) | ✅ | `vote()` проверяет все вопросы, варианты, открытость, транзакция с `IntegrityError` для гонки; `cast_vote()` требует POST; CSRF через middleware; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_missing_poll_404_and_second_vote_refused`, `test_closed_poll_refused` (в `test_polls_vote.py`), `test_missing_foreign_and_multiple_validation` (в `test_polls_vote.py`) |
| FR-1129 (результаты: числа/проценты/полосы, имена в именованном режиме) | ✅ | `results()` возвращает числа, проценты, имена; шаблон показывает `<progress>` с `aria-label`; тесты `test_detail_before_vote_and_vote_results`, `test_named_results_counts_percent_and_names` (в `test_polls_results.py`) |
| FR-1130 (границы дня Москвы, отказ после срока) | ✅ | `is_open()` использует `moscow_today()`; тест `test_closed_poll_refused` (в `test_polls_vote.py`) |
| FR-1131 (анонимный режим без имён) | ✅ | `results()` читает имена только в именованном режиме; шаблон показывает имена только если `item.names` не пуст; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_anonymous_results_have_no_names` (в `test_polls_results.py`) |
| NFR-826 (имена только в именованном режиме) | ✅ | `results.py:21` проверяет `poll.anonymity == poll.Anonymity.NAMED` перед чтением имён; тесты `test_anonymous_hides_names_and_missing_answer_refused`, `test_anonymous_results_have_no_names` |
| NFR-828 (360px, внешний CSS) | ✅ | CSS внешний (`polls.css`), подключается через `_assets.html`; шаблон использует Bootstrap-классы; `aria-label` на `<progress>` для доступности; нет inline-скриптов |
| Права (только вошедшие) | ✅ | `@login_required` на `detail()` и `cast_vote()` |
| Экранирование текста | ✅ | Django автоматически экранирует переменные в шаблонах; нет `|safe` или `mark_safe` |
| Регрессия списка/создания | ✅ | `list_page()` и `new()` не изменены; только добавлены `detail()` и `cast_vote()` |
| Отсутствие расширения среза | ✅ | Коммит затрагивает только файлы этапа 3: `urls.py`, `views.py`, `detail.html`, `test_polls_detail.py` |

## Замечания

### 1. Отсутствие новой строки в конце файлов (незначительно)

**Файлы:** `backend/templates/polls/detail.html:42`, `backend/apps/polls/views.py:90`

**Проблема:** Файлы не заканчиваются новой строкой. Это не критично, но может вызвать предупреждение от некоторых линтеров и затрудняет слияние файлов в Git.

**Рекомендация:** Добавить новую строку в конец файлов.

**Влияние:** Низкое. Не блокирует приёмку.

### 2. Потенциальное несоответствие часовых поясов в тестах (незначительно)

**Файлы:** `backend/tests/test_polls_detail.py:55`, `backend/tests/test_polls_vote.py:53`, `backend/tests/test_polls_results.py:66`

**Проблема:** Тесты используют `timezone.localdate()` для установки `ends_at`, но `is_open()` использует `moscow_today()`. Если `TIME_ZONE = "Europe/Moscow"` (что верно согласно `settings.py:197`), то они совпадают. Однако, если кто-то изменит `TIME_ZONE`, тесты могут стать нестабильными.

**Рекомендация:** Использовать `moscow_today()` в тестах для явности, либо добавить комментарий, что `timezone.localdate()` возвращает московскую дату при `TIME_ZONE = "Europe/Moscow"`.

**Влияние:** Низкое. Не блокирует приёмку при текущих настройках.

### 3. Отсутствие явного теста на гонку (race condition) (незначительно)

**Файлы:** `backend/tests/test_polls_detail.py`, `backend/tests/test_polls_vote.py`

**Проблема:** Нет явного теста с параллельными запросами для проверки обработки гонки. Однако, `vote.py:46` перехватывает `IntegrityError`, что правильно обрабатывает гонку на уровне БД.

**Рекомендация:** Добавить тест с двумя параллельными запросами (например, через `threading` или `concurrent.futures`) для явной проверки обработки гонки. Это можно сделать на этапе 4 (E2E).

**Влияние:** Низкое. Код корректно обрабатывает гонку через `IntegrityError`.

### 4. Отсутствие явного теста на CSRF (незначительно)

**Файлы:** `backend/tests/test_polls_detail.py`

**Проблема:** Нет явного теста на CSRF-защиту. Однако, Django требует CSRF для POST по умолчанию через `CsrfViewMiddleware` (включён в `settings.py:89`), а шаблон содержит `{% csrf_token %}` (`detail.html:25`).

**Рекомендация:** Добавить тест, проверяющий, что POST без CSRF-токена отклоняется (статус 403). Это можно сделать на этапе 4.

**Влияние:** Низкое. CSRF-защита работает по умолчанию.

### 5. Отсутствие явных тестов на 360px и клавиатурную доступность (незначительно)

**Файлы:** `backend/tests/test_polls_detail.py`

**Проблема:** Нет явных тестов на ширину 360px и клавиатурную навигацию. Однако, шаблон использует Bootstrap-классы, которые адаптируются, и `<input>`/`<button>` доступны с клавиатуры по умолчанию. `aria-label` на `<progress>` обеспечивает доступность для скринридеров.

**Рекомендация:** Проверить 360px и клавиатурную доступность в E2E тестах на этапе 4 (браузерные тесты).

**Влияние:** Низкое. Код использует стандартные Bootstrap-классы и HTML5-элементы, которые адаптируются.

### 6. Несовпадение селектора в CSS (незначительно, проблема этапа 2)

**Файлы:** `backend/static/polls/polls.css:6`, `backend/templates/polls/list.html:7`

**Проблема:** В `polls.css` используется `.polls-list .card`, но в `list.html` используется `data-polls-list` (атрибут), а не класс `polls-list`. Это означает, что медиа-запрос для 360px не будет работать для списка опросов.

**Рекомендация:** Исправить в `list.html`: добавить класс `polls-list` к контейнеру (`<div class="row g-3 polls-list" data-polls-list>`) или изменить CSS на `[data-polls-list] .card`. Это проблема этапа 2, не этапа 3.

**Влияние:** Низкое для этапа 3. Влияет на список опросов (этап 2).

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

## Покрытие тестов

Тесты в `test_polls_detail.py` покрывают:
- Страницу до голосования (`test_detail_before_vote_and_vote_results`)
- Голосование и результаты (`test_detail_before_vote_and_vote_results`)
- Анонимный режим (`test_anonymous_hides_names_and_missing_answer_refused`)
- Отказ при пустом ответе (`test_anonymous_hides_names_and_missing_answer_refused`)
- Страницу после окончания (`test_ended_poll_shows_results_without_voting`)
- 404 для несуществующего опроса (`test_missing_poll_404_and_second_vote_refused`)
- Повторный голос (`test_missing_poll_404_and_second_vote_refused`)

Дополнительные тесты в `test_polls_vote.py` покрывают:
- Все вопросы (`test_vote_all_questions_and_second_attempt_refused`)
- Несколько вариантов в вопросе с `multiple=True` (`test_missing_foreign_and_multiple_validation`)
- Отказ после срока (`test_closed_poll_refused`)
- Вариант из другого вопроса (`test_missing_foreign_and_multiple_validation`)
- Слишком много вариантов (`test_missing_foreign_and_multiple_validation`)

Дополнительные тесты в `test_polls_results.py` покрывают:
- Числа и проценты (`test_named_results_counts_percent_and_names`)
- Имена в именованном режиме (`test_named_results_counts_percent_and_names`)
- Отсутствие имён в анонимном режиме (`test_anonymous_results_have_no_names`)
- Число запросов (NFR-824) (`test_results_query_budget`)

## Итог

Этап 3 реализован корректно и соответствует спецификации. Код качественный, тесты покрывают основные сценарии. Замечания незначительные и не блокируют приёмку. Рекомендую принять этап с учётом замечаний для улучшения на этапе 4 или в будущих итерациях.

**Вердикт:** ПРИНЯТ С ЗАМЕЧАНИЯМИ

**Рекомендация:** Принять этап 3, учесть замечания на этапе 4 (E2E тесты, браузерные тесты).
