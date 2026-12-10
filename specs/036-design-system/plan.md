---
id: PLAN-036
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-036, ADR-0036
основан_на: SPEC-036 sha256:c4ddde6bef2e7199bcd7598cffa2149b5bd4178ddcb10657b7c13e90e2b2f436
подпись: Максим | 2026-12-10T15:23+03:00 | sha256:2df5e8a17e6688ab18e59ca4f88f332f4edd685d8d9528f1cd38c3cb1021c3b5
---

# План среза 036: дизайн-система

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| стек-бэкенд | Серверная часть не меняется: ни моделей, ни представлений, ни задач | нет |
| стек-интерфейс | Остаются шаблоны Django, HTMX, Alpine.js и Bootstrap 5 со своей темой; сборки CSS и SPA не появляется | нет |
| бд | Миграций нет | нет |
| бесплатные-компоненты | Новых библиотек нет; Bootstrap 5.3.8 уже в проекте (MIT) | нет |
| модуль-приложение | Тема остаётся общей; фичевые файлы только ссылаются на токены, новых зависимостей между модулями нет | нет |
| настройка-без-кода | Палитра — не пользовательская настройка: тема одна и меняется кодом | нет |
| интеграции-через-адаптеры | Внешних систем срез не касается | нет |
| секреты-вне-кода | Секретов не добавляется; в документах только `***` | нет |
| секреты-в-url | Адреса страниц не меняются | нет |
| sql-только-параметры | Запросов не добавляется | нет |
| двухфакторная-авторизация | Вход и права не меняются | нет |
| пдн-152фз | Персональные данные не добавляются и не переносятся | нет |
| аудит-изменений | Данные и права не меняются; журнал не затрагивается | нет |
| эталон-не-копия | Палитра выведена из темы портала; цвета, вёрстка и иконки эталона не копируются | нет |
| спека-прежде-кода | Код начинается после подписи ADR-0036 и SPEC-036 | нет |
| тест-на-требование | Каждый FR закрыт задачей и тестом `backend/tests/test_theme.py` или проходом в браузере | нет |

## Технический контекст

- Стек: Django 5.x, шаблоны + HTMX + Alpine.js, Bootstrap 5.3.8 из
  `backend/static/vendor`, свои стили — `backend/static/theme/portal.css` и
  20 фичевых файлов. Сборки CSS нет; стили подключает
  `backend/templates/_assets.html`.
- CSP (`backend/config/settings.py:222-236`): `style-src 'self'`, встроенные
  стили запрещены; поэтому всё оформление — внешние файлы, атрибуты `style=`
  недопустимы.
- Локаль и шрифт: системный набор Bootstrap (`--bs-font-sans-serif`), своих
  `@font-face` нет. Внешний вид текста не меняется, меняются только размеры и
  цвета.
- Тесты: `backend/tests/` (Django TestCase на PostgreSQL), проход в браузере —
  `backend/tests/e2e/`. Новый файл `backend/tests/test_theme.py` читает CSS и
  шаблоны как текст и не требует базы.
- Затрагиваемые файлы: `backend/static/theme/portal.css`, фичевые CSS,
  `backend/templates/_assets.html`, `backend/templates/base.html`,
  `backend/templates/home.html`, два шаблона с `style=`. Модули Django —
  только шаблоны и статика; сервисный слой не меняется.

## Токены

Слой объявляется в `backend/static/theme/portal.css` вместо текущего блока
`:root`. Значения, которые уже проходят контраст, сохраняются: меняется не
ради «нового оттенка», а ради одной роли на одно значение.

```
:root {
  /* нейтрали */
  --portal-canvas: #f3f6fb;          /* фон рабочей области */
  --portal-card: #ffffff;            /* поверхность карточки и панели */
  --portal-sunken: #e8eef9;          /* утопленная поверхность: шапка таблицы, чип, колонка */
  --portal-border: #d7deeb;          /* обычная рамка */
  --portal-line-strong: #7c8aa3;     /* линии схем и графиков: 3.49:1 на белом */
  --portal-text: #17233b;
  --portal-ink-2: #47536b;           /* вторичный текст, 7.73:1 на белом */
  --portal-muted: #5b6a85;           /* приглушённый текст, 5.04:1 на канве */

  /* бренд */
  --portal-navy-900: #0f1f3d;
  --portal-navy-800: #14284d;
  --portal-primary: #1f4f99;
  --portal-primary-hover: #173f7c;
  --portal-primary-active: #123369;
  --portal-primary-subtle: #e8eefb;
  --portal-accent: #8fb4ff;

  /* семантика: текст / подложка / рамка */
  --portal-ok: #146c43;      --portal-ok-bg: #d8f0e3;      --portal-ok-line: #a8d5bd;
  --portal-warn: #7a5200;    --portal-warn-bg: #fff3cd;    --portal-warn-line: #f5d98b;
  --portal-danger: #b02a37;  --portal-danger-bg: #fbe3e5;  --portal-danger-line: #f2b6bc;
  --portal-info: #0b5d78;    --portal-info-bg: #d6f0f7;    --portal-info-line: #a6dbe8;

  /* геометрия */
  --portal-radius-sm: 0.375rem;  /* 6 px */
  --portal-radius: 0.5rem;       /* 8 px */
  --portal-radius-lg: 0.75rem;   /* 12 px */
  --portal-radius-pill: 999px;
  --portal-shadow-panel: 0 1px 2px rgba(15, 31, 61, 0.06), 0 8px 24px rgba(15, 31, 61, 0.08);
  --portal-shadow-overlay: 0 16px 48px rgba(10, 20, 40, 0.28);
  --portal-z-bell: 20; --portal-z-slider: 30; --portal-z-topbar: 40;
  --portal-z-popup: 45; --portal-z-dialog: 50;

  /* шкала типографики: 12/13/14/16/20/24 px */
  --portal-text-xs: 0.75rem;    --portal-text-sm: 0.8125rem;
  --portal-text-md: 0.875rem;   --portal-text-base: 1rem;
  --portal-text-lg: 1.25rem;    --portal-text-xl: 1.5rem;

  /* шкала отступов: шаг 4 px */
  --portal-space-1: 0.25rem;  --portal-space-2: 0.5rem;
  --portal-space-3: 0.75rem;  --portal-space-4: 1rem;
  --portal-space-6: 1.5rem;   --portal-space-8: 2rem;
}
```

Контраст пар (посчитан для значений выше): `#17233b` на канве — 14.47:1;
`#47536b` на белом — 7.73:1; `#5b6a85` на канве — 5.04:1; `#146c43` на
`#fff` — 6.45:1, на `#d8f0e3` — 5.37:1; `#7a5200` на `#fff` — 6.92:1, на
`#fff3cd` — 6.25:1; `#b02a37` на `#fff` — 6.50:1, на `#fbe3e5` — 5.33:1;
`#0b5d78` на `#fff` — 7.37:1, на `#d6f0f7` — 6.20:1; `#0f1f3d` на
`#8fb4ff` — 7.90:1; `#8fb4ff` на `#14284d` — 7.04:1.

### Было → стало

| Было | Где сейчас | Стало |
|---|---|---|
| `#1f4f99` | `.btn-primary`, ссылки, `--bs-primary` (`backend/static/theme/portal.css:19,33`) | `--portal-primary` (значение то же, имя одно) |
| `#173f7c`, `#123369` | hover и active кнопки (`:35-36,42`) | `--portal-primary-hover`, `--portal-primary-active` |
| `#26508f` | активный пункт меню (`:101`) | подложка `rgba(255,255,255,.10)` + полоска `--portal-accent` слева |
| `#1b3a6b` | чипы и шаги мастера (`:119-120`) | `--portal-primary` для шага, `--portal-sunken` для чипа |
| `#28406b` | вкладки и инициалы (`:221,266-267`) | `--portal-primary` для вкладки, `--portal-ink-2` для инициалов |
| `#0d6efd` | неиспользуемые фолбэки `var(--bs-primary, …)`: `org/schema.css:21,22,24`, `portal.css:325,330`, `tasks/gantt.css:85` | `var(--bs-primary)` без литерала |
| `#0d4fb3`, `#e7efff`, `#0b1f44`, `#0b3a8a` | подсветка строки поиска (`:548-549`) | `--portal-primary`, `--portal-primary-subtle`, `--portal-text` |
| `#5b6472` (10 вхождений) | подписи в таблицах, журнале, календаре | `--portal-muted` |
| `#6c757d` | фолбэки `--bs-secondary-color` (12 вхождений: messenger ×5, schema ×2, servicedesk/board, lists/lists, tasks/tasks, portal ×2) | `--portal-muted` через `--bs-secondary-color` |
| `#a02334`, `#b42318` | статус фото, ошибки импорта и базы знаний (`:272,279,570`) | `--portal-danger` |
| `#e8eef9` | чипы, шаги мастера (`:119,162`) | `--portal-sunken` |
| `#d9e4f8` | hover чипа (`:163`) | `--portal-sunken` (hover — `--portal-border` подложкой) |
| `#eef2fa` (4) | шапка таблицы, TOTP-секрет, резервные коды, ссылка-приглашение (`:121,124,168,174`) | `--portal-sunken` |
| `#fff` (24) | карточки, панели, шапки слайдера | `--portal-card` или `var(--bs-body-bg)` по роли |
| `#f8f9fa` | колонка канбана списков (`lists/board.css:2`) | `--portal-sunken` + рамка `--portal-border` |
| `#f5f6f7` | колонка канбана сервис-деска (`servicedesk/board.css:4`) | `--portal-sunken` + рамка `--portal-border` |
| `#eceff3` / `#5b6472` | выходной день календаря (`:301`) | `--portal-sunken` / `--portal-muted` |
| `#f8d7da` / `#842029` | праздник (`:302`) | `--portal-danger-bg` / `--portal-danger` |
| `#fff3cd` / `#664d03` | сокращённый день (`:303`) | `--portal-warn-bg` / `--portal-warn` |
| `#d1e7dd` / `#0f5132` | рабочий день (`:304`) | `--portal-ok-bg` / `--portal-ok` |
| `#cfe2ff` / `#084298` | короткий день (`:305`) | `--portal-info-bg` / `--portal-info` |
| `#e6f4ea` / `#14532d` | добавленная строка сравнения (`:491`) | `--portal-ok-bg` / `--portal-ok` |
| `#fdecea` / `#7f1d1d` | удалённая строка сравнения (`:492`) | `--portal-danger-bg` / `--portal-danger` |
| `#dbe4f5` / `#28406b` | инициалы без фото (`:221`) | `--portal-sunken` / `--portal-ink-2` |
| линия `#d7deeb` (фолбэк `#adb5bd` не применяется) | линии схемы структуры (`org/schema.css:17`), 1.35:1 | `--portal-line-strong` (3.49:1) |
| `#dee2e6` (30, из них 29 — неиспользуемые фолбэки) | рамки в фичевых файлах | `--portal-border` |
| `#212529` | текст Ганта и схемы | `--portal-text` |
| `#bbb`, `#555`, `7pt`, `8pt` | печатные подписи (`lists/labels.css`) | остаются, но только внутри `@media print` |

## Переменные Bootstrap

Дополнение к блоку `:root` — перекрашиваются те переменные, которые рисуют
компоненты. Сплошные `--bs-success/danger/warning/info` не трогаются: у
`text-bg-warning` подпись чёрная и рассчитана на светлый фон.

```
:root {
  --bs-card-bg: var(--portal-card);
  --bs-border-color-translucent: var(--portal-border);
  --bs-secondary-color: var(--portal-muted);
  --bs-secondary-bg: var(--portal-sunken);
  --bs-tertiary-bg: var(--portal-sunken);
  --bs-primary-text-emphasis: #143a75;
  --bs-primary-bg-subtle: var(--portal-primary-subtle);
  --bs-primary-border-subtle: #c7d7f1;
  --bs-success-text-emphasis: #0f5132;
  --bs-success-bg-subtle: var(--portal-ok-bg);
  --bs-success-border-subtle: var(--portal-ok-line);
  --bs-danger-text-emphasis: #7f1d1d;
  --bs-danger-bg-subtle: var(--portal-danger-bg);
  --bs-danger-border-subtle: var(--portal-danger-line);
  --bs-warning-text-emphasis: var(--portal-warn);
  --bs-warning-bg-subtle: var(--portal-warn-bg);
  --bs-warning-border-subtle: var(--portal-warn-line);
  --bs-info-text-emphasis: var(--portal-info);
  --bs-info-bg-subtle: var(--portal-info-bg);
  --bs-info-border-subtle: var(--portal-info-line);
}
.btn-primary { --bs-btn-focus-shadow-rgb: 31, 79, 153; }

/* Bootstrap 5.3.8 задаёт варианты кнопок литералами, а не через
   --bs-secondary-color: .btn-outline-secondary{--bs-btn-color:#6c757d;…}.
   Поэтому 296 кнопок перекрашиваются явным правилом, а не переменной. */
.btn-outline-secondary {
  --bs-btn-color: var(--portal-ink-2);
  --bs-btn-border-color: var(--portal-border);
  --bs-btn-hover-color: var(--portal-text);
  --bs-btn-hover-bg: var(--portal-sunken);
  --bs-btn-hover-border-color: var(--portal-border);
  --bs-btn-active-color: var(--portal-text);
  --bs-btn-active-bg: var(--portal-sunken);
  --bs-btn-active-border-color: var(--portal-border);
  --bs-btn-disabled-color: var(--portal-muted);
  --bs-btn-disabled-border-color: var(--portal-border);
  --bs-btn-focus-shadow-rgb: 31, 79, 153;
}
```

Проверка глазами по шаблонам: `alert-*` (85 цветных вариантов) читает
`--bs-*-text-emphasis`/`-bg-subtle`; `.text-muted` (227) — `--bs-secondary-color`;
`.card` — `--bs-card-bg`; `.btn-outline-secondary` (296) — **только** правило
выше (переменная `--bs-secondary-color` его не красит); счётчик и бейджи —
`--bs-primary-rgb`.

## Изменения по шагам

### Шаг 1. Токены — только `portal.css`

- Заменить блок `:root` (`backend/static/theme/portal.css:5-30`) на слой
  токенов и перекраску Bootstrap выше.
- Переписать существующие правила файла на токены: `.btn-primary`,
  `.btn-outline-primary`, `.btn-outline-secondary`, фокус полей, `.chip`, `.wizard-steps`,
  `.totp-secret`, `.grid-table thead th`, `.empty-state` (два определения
  свести в одно), `.person-photo`/`.person-initials`, `.card-tab`,
  `.cal-*`, `.kb-diff-*`, `.search-row[data-selected]`, `.bell-panel`,
  `.slider-panel`, `.dialog-panel` — значения из таблицы «было → стало».
- Активный пункт меню: убрать `background: var(--portal-navy-600)`, добавить
  `background: rgba(255,255,255,.10)` и
  `box-shadow: inset 3px 0 0 var(--portal-accent)`.
- Счётчик меню: правило `.app-menu .badge.text-bg-primary` с подложкой
  `--portal-accent` и текстом `--portal-navy-900`. Класс в шаблоне не
  меняется; `!important` нужен, потому что `.text-bg-primary` ставит цвета
  с `!important`.
- Тени и `z-index` заменить на токены: слайдер, диалог, датапикер,
  верхняя панель, колокольчик, поиск.
- Шаблоны не трогаются (NFR-879).

### Шаг 2. Видимые правки

- `--bs-card-bg` применяется ко всем `.card` в шаблонах; отдельный класс
  поверхности `.portal-surface` для слайдера, колонки канбана и пустого
  состояния.
- Плашки критичности в списке и карточке заявки: шаблоны
  `backend/templates/servicedesk/list/_grid.html` и
  `backend/templates/servicedesk/card/_card.html` получают класс состояния
  по уровню; словарь соответствия — в теге шаблона, не в CSS (уровни
  настраиваемые, инвариант «настройка-без-кода»).
- Фокус кнопки: ореол брендовый, не `#3184fd`.
- Колонки канбана: `--portal-sunken` + рамка; карточки внутри — белые.
- Печатные подписи `7pt`/`8pt` переносятся в `@media print`.

### Шаг 3. Компоненты и гигиена

- Один набор классов канбана: `lists/board.css` и `servicedesk/board.css`
  сливаются в общий блок в `portal.css`, фичевые файлы остаются только с
  отличиями (ширина колонки, подписи).
- Мобильный переход «таблица → карточка»: общий блок правил
  `[data-narrow="cards"]`/`[data-label]` вместо восьми копий; страницы
  получают общий атрибут разметки.
- Удалить повторные определения `.empty-state`, `.person-photo`, `.top-link`,
  `.grid-table thead th`; оставить действующее (последнее) поведение.
- Убрать `style=` из `backend/templates/servicedesk/reports/page.html:3`
  и `backend/templates/disk/settings.html:7` — классы в теме.
- Убрать вторую ссылку на `disk.css` в `backend/templates/_assets.html:23`.
- Перенести подключения стилей из `<body>` в `<head>`: `feed/body.html`,
  `lists/_assets.html`, `lists/labels.html`, `tasks/gantt.html`,
  `servicedesk/board/page.html`.
- Убрать выбор стилей по префиксу адреса: `_assets.html` получает
  `{% block page_css %}`, каждая страница подключает свой файл; условие
  `request.path` исчезает, и `/tickets/…` больше не остаётся без
  `servicedesk/lists.css` (сейчас условие — `backend/templates/_assets.html:36`).

### Шаг 4. Экраны

- Типографика: привести размеры в шаблонах и CSS к шести ступеням
  `--portal-text-*`; заменить `12px`, `0.85em`, `0.92rem`, `1.15rem` и
  подобные; `0.875rem` (14 px) уже в шкале — заменить на токен, а не удалять.
- Отступы: `.app-main` 24 px на широком экране и 16 px на узком (сейчас
  `1.25rem`/`0.9rem`), карточка 16 px, между секциями 24 px.
- Главная (`backend/templates/home.html`): блок «Требует меня» — назначенные
  заявки и задачи со счётчиками, блок «Последнее» — последние записи ленты и
  документы, ниже — разделы по группам. Данные берутся существующими
  службами модулей; новых запросов к чужим моделям нет (инвариант
  «модуль-приложение»), при отсутствии данных — пустое состояние.

## Модель данных

Данных и миграций нет: срез меняет только оформление и разметку шаблонов.
Настройки темы не хранятся (тёмная тема вне среза).

## Контракты

Новых маршрутов нет; адреса, права и форматы ответов не меняются.
Затрагиваемые страницы: `/` (состав блоков), списки и карточки заявок
(разметка плашки), все страницы — подключение стилей. HTMX-фрагменты
сохраняют свои адреса; меняется только разметка внутри.

## Интеграции

Внешних систем срез не касается; персональные данные никуда не уходят.

## Проверка

Новый файл `backend/tests/test_theme.py` (обычный `unittest`, читает файлы;
базы не требует, но под pytest общая autouse-фикстура `valkey_clean`
(`backend/tests/conftest.py:40`) поднимает Valkey — как и для остальных
тестов backend):

| Тест | Что закрывает |
|---|---|
| `test_tokens_are_declared` | FR-1213: все токены, семантические тройки и шкалы объявлены |
| `test_text_pairs_meet_aa` | NFR-875, FR-1218: контраст всех пар не ниже 4.5:1 |
| `test_menu_badge_contrast` | FR-1216: подложка к меню и текст к подложке ≥ 4.5:1 |
| `test_bootstrap_variables_remapped` | FR-1214: `--bs-card-bg`, `--bs-border-color-translucent`, `--bs-secondary-color`, `*-subtle`/`*-text-emphasis` и `--bs-btn-focus-shadow-rgb` заданы токенами, а сплошные `--bs-success/danger/warning/info` не тронуты |
| `test_bootstrap_secondary_button_uses_tokens` | FR-1214: `.btn-outline-secondary` перекрашен явным правилом, а не переменной (Bootstrap задаёт цвет литералом) |
| `test_no_literal_colors_outside_theme` | FR-1213, NFR-878: вне `theme/` и `vendor/` нет hex, `rgb()`, `hsl()` |
| `test_no_bootstrap_blue` | FR-1215: `#0d6efd` в прикладном CSS отсутствует |
| `test_menu_active_uses_accent_bar` | FR-1215: активный пункт — подложка и полоска accent |
| `test_no_inline_style_attributes` | FR-1222: в шаблонах нет `style=` |
| `test_stylesheet_linked_once` | FR-1222: `disk.css` подключён один раз |
| `test_no_path_prefix_stylesheets` | FR-1222: в `_assets.html` нет выбора стилей по `request.path` |
| `test_no_duplicate_component_selectors` | FR-1221: дубли из списка ADR отсутствуют |
| `test_type_and_space_scales` | FR-1219, FR-1220: шкалы `--portal-text-*`/`--portal-space-*` объявлены; во всём прикладном CSS нет `font-size` вне шкалы, кроме `@media print` и `vendor/` |
| `test_shadow_budget` | NFR-880: нет `filter`/`backdrop-filter`/фоновых изображений; теней высоты (панель и оверлей) не больше двух; размытие не больше 48 px |

Проход в браузере (существующий, без правки сценариев): 360 px для входа,
«Безопасности», списка и карточки заявки; проверка «карточка отличается от
фона» — вычисленный `background-color` `.card` равен `rgb(255,255,255)`, а
`body` — нет. Визуальная приёмка — владельцем по снимкам восьми страниц
(вход, Главная, список заявок, карточка заявки, канбан, задачи, база знаний,
оргструктура), до и после.

## Риски

- **Специфичность Bootstrap.** `text-bg-*` ставит цвета с `!important`;
  счётчик перекрашивается правилом с `!important` и более точным
  селектором, иначе останется прежним. Проверяется тестом и снимком.
- **Белые карточки меняют вес страницы.** Главная и списки станут светлее;
  если владельцу не понравится, откат — одна переменная `--bs-card-bg`.
- **Слияние канбанов** затрагивает две страницы с разной разметкой; делается
  отдельным коммитом после зелёных тестов обоих модулей.
- **Плашки критичности** зависят от настраиваемых уровней; соответствие
  «уровень → класс» не зашивается в CSS, иначе нарушится
  «настройка-без-кода».
- **Печать.** Перенос `pt` в `@media print` может изменить печатные формы;
  проверяется печатью этикеток вручную.
- **Слои наложения.** Свои `z-index` 20–50 живут ниже bootstrap-овских
  слоёв 1000–1090: если компонент Bootstrap (dropdown, modal, tooltip)
  окажется на одной странице с диалогом или слайдером, порядок между ними
  задаёт Bootstrap, а не токены. Проверяется на страницах с выпадающими
  меню; при конфликте свои уровни поднимаются до 1030–1060 с сохранением
  порядка, а тест сверяет относительный порядок, а не числа.
- **Снимки не автоматизируются.** Попытка сравнивать скриншоты в CI на
  самоподписанном стенде даёт ложные падения; визуальная приёмка — глазами
  владельца, автоматика проверяет только измеримое (контраст, литералы,
  CSP, размеры).