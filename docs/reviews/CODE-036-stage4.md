---
id: REV-CODE-036-stage4
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-036-stage4 (T-36013, T-36015, T-36017; commits 7463db4, ffa455e; PLAN-036 шаги 3–4)
исполнитель: alibaba-token-plan/qwen3.8-flash
дата: 2026-12-10
---

# Ревью кода шагов 3–4 среза 036 «Загрузка стилей, гигиена, шкалы»

## Вердикт

**Вернуть на доработку.** Ядро шага 3 сделано по плану: выбор стилей в
`_assets.html` перешёл с префиксов `request.path` на `request.resolver_match`
(namespace/view_name), `disk.css` подключён один раз, `style=` из шаблонов
убран, дубли компонентных селекторов сведены, канбан списков и сервис-деска
слит в общие классы `board-column`/`board-card`, шкалы типографики и отступов
соблюдены, печать изолирована в `@media print`. `test_theme.py` — 14 passed,
регрессия `test_lists_labels.py`/`test_sd_list.py`/`test_sd_card.py` — 69
passed. Но две группы дефектов блокируют этап:

1. **Двойное подключение стилей страницы.** `{% block page_css %}` объявлен
   *внутри* `{% block content %}` (`servicedesk/board/page.html:5`,
   `lists/labels.html:5`, `tasks/gantt.html:5`). Django (5.2.17, проверено
   прогоном шаблона в контейнере проекта: `LINK_COUNT=2`) рендерит такой
   вложенный блок дважды — в `<head>` базового шаблона и в теле страницы на
   своём месте внутри content. Итог: `servicedesk/board.css`,
   `lists/labels.css`, `tasks/gantt.css` грузятся два раза на каждой полной
   странице — прямое нарушение FR-1222 «один файл не подключается дважды»;
   `test_stylesheet_linked_once` проверяет только `_assets.html` и дефект не
   ловит. Правка: перенести объявление блока на верхний уровень шаблона
   (вне content).
2. **Потерянные стили подстраниц.** Условия `view == "absences"` и
   `view == "reports"` соответствуют только индексным представлениям, тогда как
   прежние условия по подстроке пути покрывали весь раздел: карточка
   отсутствующего (`view "absence"`, `absence-edit`), «Настройки отсутствий»
   (`absence-settings`, путь `/settings/absences/`), карточка отчёта
   (`report`), форма (`report-new`, `report-edit`) и `report-settings` больше
   не получают `org/absences.css` / `org/reports.css`, а шаблоны
   `org/absences/{card,settings}.html` и `org/reports/{card,form,settings}.html`
   используют классы `.absences-page`/`.reports-page`/`.report-text`,
   определённые только в этих файлах. Это регрессия оформления на 5+
   страницах; автоматикой не покрыта.

Обе группы чинятся малыми правками (см. рекомендации). Остальное —
неблокирующие замечания.

## Таблица находок

| № | Вид | Где | Суть | Рекомендация |
|---|-----|-----|-----|--------------|
| 1 | блокер | `servicedesk/board/page.html:4–5`, `lists/labels.html:4–5`, `tasks/gantt.html:4–5` | Вложенный `{% block page_css %}` внутри `{% block content %}` рендерится и в `<head>` (блок базы), и в теле (узел блока внутри content) — empirically: probe на Django 5.2.17 проекта, `LINK_COUNT=2`. Двойная загрузка одного файла — против FR-1222. На HTMX-фрагментах (`layouts/fragment.html` тоже рендерит блок перед content) — та же пара. | Объявить `{% block page_css %}<link …>{% endblock %}` на верхнем уровне шаблона (после `{% extends %}`, вне content) во всех трёх файлах; для 100% гарантии — добавить в `test_stylesheet_linked_once` скан всех шаблонов на повтор `<link>` в одном выводе (или хотя бы запрет вложенности `page_css` в `content`). |
| 2 | блокер | `templates/_assets.html:10–11` | `view == "absences"` / `view == "reports"` потеряли подстраницы (`absence`, `absence-edit`, `absence-settings`, `report`, `report-new`, `report-edit`, `report-settings`), ранее попадавшие под условия `'/absences/' in request.path` / `'/reports/' in request.path`. Классы `.absences-page`/`.reports-page`/`.report-text` определены только в соответствующих фичевых CSS (grep по `static/`). | Расширить условия (`view|slice:":7" == "absence" and view != …` — надёжнее: `{% if view == "absences" or view|slice:":8" == "absence-" %}` аналогично collab; либо `or view == "report"`), либо перенести эти файлы в верхнеуровневые `page_css`-блоки шаблонов раздела (что одновременно лечит находку 1). Правку прикрыть тестом на резолв. |
| 3 | ок | `templates/_assets.html:4–19` | Механизм по `request.resolver_match`: namespace-проверки (`messenger`, `disk`, `documents`, `tasks`, `groups`, `approvals`, `calendar`, `instructions`, `polls`, `lists`, `feed`) соответствуют `app_name` в urls-файлах (проверено grep по всем urls.py); безымянные приложения (`core`, `org`, `collabs`, `servicedesk`) использованы через `view_name`: `/tickets/`, `/tickets/board/` → `sd-ticket-*` (`servicedesk/urls.py` без `app_name`) получают `servicedesk/lists.css` — закрывает известную дыру прежнего условия (`slice:':12' == '/servicedesk'`); `/collab/` — все 26 имён с `collab-`; `/structure/schema/` — единственный view `structure-schema`; `/kb/` — namespace `knowledge`, собственного CSS нет (все `.kb-*` в теме); `/me/` — собственной CSS-файла нет; `/lists/`, `/feed/`, `/`, `/absences/` (индекс), `/reports/` (индекс) ✓. `request.path` осталось только для скриптов (не противоречит FR-1222 про стили). | — |
| 4 | ок | `layouts/fragment.html`, `feed/body.html`, `feed/card.html`, `servicedesk/list/_grid.html`, `board/_column.html` | Фрагментная загрузка стилей корректна: `fragment.html` выводит `page_css` перед content; «сырые» фрагменты (`_grid`, `_column`, `_total`, `feed/card`) рендерятся `render()` без layout и получают CSS страницы-хозяина: ленты — `/feed/` (ns feed) и Главная (`view == "home"`), канбан-колонки — board-страница, сетка заявок — `/tickets/` (sd-префикс) ✓. Удалённые `<link>` из feed-шаблонов компенсированы условием в `_assets` ✓. | — |
| 5 | замечание | `templates/lists/_assets.html` | Файл жив, но не включён ни из одного шаблона/кода (grep `lists/_assets` — только сам файл): подключение переехало в `_assets.html` по ns=="lists". Мёртвый шаблон. | Удалить файл (шаг 3 плана предписывал перенос его содержимого). |
| 6 | замечание | `templates/lists/board/page.html:5`, `templates/tasks/_links.html:2` | `lists/board.css` подключён сырым `<link>` в content (body) — не через `page_css`; `tasks/links.css` включается внутри `tasks/_card.html` (в т.ч. фрагментами). В списке body→head плана эти файлы прямо не названы, но FR-1222 требует head для полных страниц. | При правке находки 1 завернуть в `page_css` верхнего уровня (для `_links` — оставить inline только в чисто фрагментных контекстах). |
| 7 | ок | Гигиена (grep по `templates/`, `static/`) | `style=` — 0 вхождений; `disk.css` — единственное подключение; `#0d6efd`/`#0d4fb3` — нет; hex/rgb/hsl вне `theme/`+`vendor/` — нет; дубли `.empty-state`, `.person-photo`, `.top-link`, `.grid-table thead th` — по одному базовому определению (контекстные оверрайды не дубли); канбан: общие `.board-column`/`.board-card` в теме, фичевые файлы — только отличия (ширина колонки, заголовки, meta) ✓ FR-1221. | — |
| 8 | ок | Шкалы (grep `font-size` по прикладному CSS) | Все экранные размеры — 0.75/0.8125/0.875/1/1.25/1.5 rem (ступени FR-1219); `pt` (7/8/9/10) только внутри `@media print` (`labels.css`, `tasks.css:82`); `.app-main` — 24 px / 16 px токенами (`--portal-space-6/-4`, `ffa455e`). Объём прикладного CSS 1400 → 1504 строк (+7,4 %, NFR-876 ≤ 15 % ✓). | — |
| 9 | замечание | `theme/portal.css:230,266,212,232,337,588` | Литеральные размеры/радиусы не токенизированы: шаги 4 плана говорили «заменить на токен, а не удалять» — значения в шкале, но `0.875rem` и т.п. пишутся числом; `border-radius: 1rem` (chip, wizard-steps), `0.6rem` (slider-section, мобильный dialog), `0.75rem` (kb-tag-suggest) — вне шкалы радиусов FR-1220 (6/8/12/pill); padding-значения 0.35/0.6/0.9/1.1rem — не кратны 4 px (буква FR-1220), план конкретизировал только основные отступы (сделано). Автотест проверяет лишь font-size и наличие шкал. | Свести к токенам при следующем касании; радиусы — отдельным мини-проходом, если владелец захочет буквально FR-1220. |
| 10 | ок | `templates/` grep `data-bs-toggle`, `modal-`, `tooltip` | В шаблонах нет ни одного Bootstrap-компонента с z-index 1000+ (dropdown/modal/tooltip/popover не используются) — риск плана «слои 20–50 против 1000+» на текущем коде не реализуется; порядок своих уровней сохранён. | При появлении dropdown на странице с диалогом — поднимать уровни по описанию риска (1030–1060). |
| 11 | замечание | `_assets.html` × `templates/servicedesk/*` | Публичная форма заявки (`sd-request-form`, база `base_public.html` тоже включает `_assets.html`) теперь догружает `servicedesk/lists.css` (по sd-префиксу view) — раньше не загружала. В файле только селекторы с `data-sla-*`/`data-answer-*` и `@media` — без body-level правил, визуально без влияния. | Оставить; отметить в снимках приёмки. |
| 12 | ок | Тесты (изоляция без нарушения замка) | `tests/test_theme.py`: **14 passed за 0.74 s**. `test_lists_labels.py tests/test_sd_list.py tests/test_sd_card.py`: **69 passed за 264.71 s**. Прогнано на отдельной тестовой базе (`DATABASE_MIGRATE_URL` → `…/crm_s036`, Valkey db 14), чтобы `create_test_db(autoclobber)` не уничтожил базу идущего под `test.lock` полного прогона; `test_crm_s036` удалена штатным `destroy_test_db`. Ослаблений/скипов в диффе тестов нет — после ревью этапа 1 проверки только ужесточены. | — |
| 13 | отдельно | `home.html` / FR-1223 | Главная («Требует меня», «Последнее») не реализована: T-36018 не отмечена выполненной, владельческое решение не принято. Это не дефект срезованных шагов — в этом срезе не блокер, учтено отдельно. | Не трогать до решения владельца. |

## Что не проверялось и почему

- **Полная регрессия backend и e2e-проход 360 px** — этап 6; полный прогон
  идёт отдельно под `test.lock` (запускать второй раз запрещено заданием).
- **Визуальная приёмка (снимки «до/после»)** — человек-шаг владельца;
  регрессии отсутствий/отчётов подтверждены по коду и классам шаблонов, в
  браузере не смотрели.
- **Реальная загрузка двойных `<link>` в Chromium** (кэш памяти, FOUC) — не
  мерили; зафиксирован сам факт двойного тега, что уже против FR-1222.
- **Численная проверка NFR-876 «число файлов на странице»** — для /tickets/ и
  канбана список вырос на один файл (это предписано самим планом — закрытие
  дыры `/tickets/…` без `servicedesk/lists.css`); инструментального замера по
  всем страницам не делали.
- **Производительность тега `priority_tone` на больших списках** — профилем не
  мерили (см. stage-3, находка 6).

## Итог

Вердикт: **Вернуть на доработку**. Блокирующие: находки 1 (двойное
подключение `board.css`/`labels.css`/`gantt.css` — FR-1222) и 2 (потеря
`org/absences.css`/`org/reports.css` на подстраницах). Обе правятся без
изменения дизайна: поднятие `page_css` на верхний уровень шаблонов и
расширение условий в `_assets.html` (или перевод этих двух файлов в
page_css-блоки). После правок — повторный `test_theme.py` плюс точечный тест
на резолв стилей для /absences/5/, /settings/absences/, /reports/5/,
/reports/settings/ и на единственный `<link>` на страницу. Замечания 5, 6, 9,
11 — в следующий проход.
