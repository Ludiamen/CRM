---
id: REV-SPEC-029
вид: отчёт
статус: черновик
версия: 1
проверяет: SPEC-029 sha256:cc2a3f78d3469042222cfbc44281e88b8fb5066e7c75c565bd25f7a7deae2a36
исполнитель: alibaba-token-plan/qwen3.8-max
дата: 2026-12-30
---

# Ревью SPEC-029 «Срез 029: опросы» (восстановленный документ)

Проверяющий — `alibaba-token-plan/qwen3.8-max` (семейство Qwen, Alibaba Token
Plan, internal). Автор документа — DeepSeek V4.1 Flash (семейство DeepSeek);
ревьюер — модель другого семейства и не ниже класса автора, независимость по
правилу владельца 2026-11-28 соблюдена. Основания: HEAD `fbfc64bf` ветки
`main`, текст `specs/029-polls/spec.md` (untracked, восстановлен), код
`backend/apps/polls/**`, тесты `backend/tests/test_polls_*.py` и
`backend/tests/e2e/test_t29_polls.py`, принятая приёмка
`specs/029-polls/acceptance.md` (коммит `621922a6`), ревью
`docs/reviews/ACCEPT-029.md` и `CODE-029-stage1/2/3.md`. Отпечаток переснят
`python3 tools/sdd.py отпечаток` — `sha256:cc2a3f78…`; он же в `основан_на`
PLAN-029 — цепочка SPEC → PLAN цела. Ревьюер не менял код и проверяемый
документ.

## Вердикт

**Годен к подписи. Блокеров нет.**

Все 14 FR (FR-1123…FR-1136) и 7 NFR (NFR-824…NFR-830) сверены с фактическим
кодом и тестами принятого среза; сценарии и приёмочные пункты соответствуют
тестам; «Вне рамок» совпадает с ограничениями приёмки и корректно выносит
связь с обращением (срез 045) и уведомления (срез 047) за рамки 029.

## Проверка требований по коду и тестам

| Требование | Подтверждение в коде/тестах | Статус |
|---|---|---|
| FR-1123 (пять таблиц, пределы 200/1–10/300/2–10/200, `named`/`anonymous`, дата по Москве) | `models.py`, `services/create.py:9–14,34–42,73–79`; `test_polls_create.py::test_limits_and_errors` (пустое название, режим, 1 вариант, дубликат `casefold`, 11 вопросов, прошедшая дата), `test_no_end_date_is_allowed` | ✅ |
| FR-1124 (создание только `feed.moderate`, 403, нет кнопки) | `views.py:44` (в исходном 029 — `require_permission`, ныне расширен 045 до `require_any_permission`); `test_polls_pages.py::test_create_page_permission_and_success` (403), `test_menu_and_list_empty` (нет `data-polls-new`) | ✅ |
| FR-1125 (ошибки формы, ввод сохраняется) | `views.py:47–66`; `test_polls_pages.py::test_create_errors_keep_input` | ✅ |
| FR-1126 (порядок списка, аннотация без N+1, пустое состояние) | `services/listing.py`; `list.html` (`data-polls-empty`); `test_polls_results.py::test_list_active_before_ended`, `test_polls_pages.py` | ✅ |
| FR-1127 (форма до голосования, результаты после, 404) | `views.py:68–78`; `test_polls_detail.py` (4 теста, включая `test_missing_poll_404_…`) | ✅ |
| FR-1128 (одна попытка, все вопросы, выбор, принадлежность, срок, гонка, CSRF) | `services/vote.py:22–48`, `models.py:70`; `test_polls_vote.py`, `test_polls_boundaries.py::test_duplicate_ballot_race_branch`, `{% csrf_token %}` в `detail.html` | ✅ |
| FR-1129 (числа, проценты round, полосы с подписью, имена в именованном) | `services/results.py:27–40`, `detail.html` (`<progress aria-label>`); `test_polls_results.py::test_named_results_counts_percent_and_names` (67/33 %) | ✅ |
| FR-1130 (срок по Москве: в день окончания можно, после — нет) | `services/vote.py:14–15` (`moscow_today() <= ends_at`); `test_polls_vote.py::test_closed_poll_refused`, `test_polls_detail.py::test_ended_poll_…` | ✅ |
| FR-1131 (режим на опрос, неизменяем; имена не читаются) | `models.py:22` + CheckConstraint; `results.py:20–26`; `test_polls_results.py::test_anonymous_results_have_no_names`, E2E `test_t29_anonymous_hides_names` | ✅ |
| FR-1132 (`poll.created` без текстов; голоса не журналируются) | `create.py:90–91`; `test_polls_create.py`, `test_polls_pages.py::test_list_active_before_ended_and_journal` | ✅ |
| FR-1133 (меню order 9, кнопка по праву) | `menu.py:5–6`; `test_polls_pages.py::test_menu_and_list_empty`; точные списки на коммите приёмки: 31 → 32, 27 → 28 | ✅ |
| FR-1134 (тесты служб/страниц/границ + 3 сценария × 4 браузера) | 6 файлов юнит/страничных тестов (23 теста, зелены в ВМ), `e2e/test_t29_polls.py` — 3 сценария; браузерный проход 3/3 × 4 зафиксирован в приёмке и `REV-ACCEPT-029` | ✅ |
| FR-1135 (виджет даты, 360 px, внешние CSS/JS, клавиатура, `aria-label`) | `new.html:23–32` (`data-datefield`, `hx-get /ui/date-picker/`), `polls.css` (`@media (max-width: 575.98px)`), `polls.js` (внешний, IIFE, без `eval`); `test_polls_pages.py::test_new_page_has_portal_date_widget`, E2E `test_t29_mobile_360` | ✅ |
| FR-1136 (границы модуля, каскады, обратимость) | `test_polls_boundaries.py` (импорты, каскады, `test_migration_is_reversible`); grep: ядро `polls` не импортирует | ✅ |
| NFR-824 (без N+1; результаты ≤ 7 запросов) | `listing.py` (один запрос), `test_polls_results.py::test_results_query_budget` (`<= 7`) | ✅ |
| NFR-825 (одна попытка, `IntegrityError`) | `vote.py:40–47`; `test_duplicate_ballot_race_branch` | ✅ |
| NFR-826 (анонимность: имена не читаются) | `results.py:20–26`; тесты результатов, детали и E2E | ✅ |
| NFR-827 (100×10 вопросов×1000 голосов, p95 ≤ 1 с — не измерялся, backlog) | Честно указан как непроверенный; совпадает с `acceptance.md:62–63` и находкой 1 `REV-ACCEPT-029` | ✅ |
| NFR-828 (360 px, внешние стили/скрипты, подписи полос) | `polls.css`, `polls.js`, `_assets.html:15`, `<progress aria-label>`; E2E `test_t29_mobile_360` | ✅ |
| NFR-829 (обратимость `polls 0001`, каскады) | `test_polls_boundaries.py` | ✅ |
| NFR-830 (нет новых библиотек) | Bootstrap-полосы `<progress>`, стандартный Django; новых пакетов в срезе нет | ✅ |

Нумерация: SPEC-028 заканчивается FR-1122/NFR-823 — диапазоны FR-1123…1136 и
NFR-824…830 продолжают серию без коллизий (grep по `specs/` и `docs/`: иных
использований нет). Ключевые сущности соответствуют моделям; инварианты
(«модуль-приложение», «права и минимум доступа», «аудит-изменений»,
«пдн-152фз», «секреты-вне-кода», «sql-только-параметры»,
«тест-на-требование», «стек») — коды конституции либо общепринятые в планах
названия (041, 045, 047, 049 используют те же имена строк).

## Таблица находок

| № | Критичность | Где | Суть | Рекомендация |
|---|---|---|---|---|
| 1 | низкая | FR-1130, FR-1134, FR-1135, NFR-824, NFR-827, NFR-828 (строки «источник») | Трёхзначные `NFR-002/007/009/010` без префикса — это базовые NFR спеки 001 (`specs/001-access/spec.md:782–808`: 500 мс, CSP без `unsafe-inline`, 4 браузера + 360 px, Europe/Moscow), а не TGT-NFR, где серия двузначная (NFR-01…24). Семантика ссылок верна, но адресат неявен; SPEC-049 для того же пишет «SPEC-001 NFR-009» | При следующей правке добавить префикс «SPEC-001» (или форму «TGT-NFR/NFR-NN»). Не блокирует: ворота эти ссылки не проверяют, прецедент bare-ссылок есть в принятом SPEC-049 |
| 2 | низкая | NFR-829 (источник) | «NFR-008» в SPEC-001 — «журнал только дополняется», что семантически не связано с обратимостью миграций; по смыслу ближе TGT-NFR/NFR-08 (RPO/RTO, восстановление) | Уточнить адресата при следующей правке. Не блокирует |
| 3 | инфо | строки 17–18 | `crm-work/slice029/owner-answers-2026-12-06.md` отсутствует в дереве и истории git; состав среза подтверждается committed-приёмкой и `REV-ACCEPT-029` | См. находку 1 отчёта REV-ADR-0028 |
| 4 | инфо | «Вне рамок», сценарий 3 п. 3 | Связь варианта с обращением и уведомления корректно вынесены за рамки 029 и отнесены к срезам 045/047; утверждённые SPEC-045/SPEC-047 и текущий код (`feedback_item`, `polls.feedback_started`) не противоречат спеке 029 | Нет |
| 5 | инфо | frontmatter | `зависит_от` включает ADR-0028 (черновик): утверждение SPEC-029 возможно только после подписания ADR-0028 — естественный порядок цепочки | Подписывать в порядке ADR-0028 → SPEC-029 → PLAN-029 → TASKS-029 |

## Ворота и тесты

- `python3 tools/sdd.py проверить` — **ошибок: 0** (единственное предупреждение
  не связано с 029: `CODE-025-stage1.md:412`).
- `python3 -m unittest discover -s tools -p "test_*.py"` — 176 тестов, OK.
- Целевой прогон в ВМ (стенд на `main`): 6 файлов тестов опросов —
  **23 passed** (61.31 с); E2E-сценарии среза подтверждены приёмкой (3/3 × 4).
