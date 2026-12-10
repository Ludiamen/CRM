---
id: TASKS-036
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-036
основан_на: PLAN-036 sha256:2df5e8a17e6688ab18e59ca4f88f332f4edd685d8d9528f1cd38c3cb1021c3b5
подпись: Максим | 2026-12-10T15:23+03:00 | sha256:22bdcfbeb7717833c37b00d83887371be44edae690819f5b56570701117fe7ab
---

# Задачи среза 036: дизайн-система

Этапы идут последовательно; этап 2 (шаг 1) не начинается, пока этап 1 не
закрыт ревью. Внутри этапа сначала пишутся падающие тесты (RED), затем
реализация до зелёного (GREEN). Общий файл
`backend/static/theme/portal.css` — один автор за
раз. Каждый этап заканчивается независимым ревью и коммитом. Прогоны с общей
базой — под замком `crm-work/slice036/test.lock`;
долгие — `systemd-run --user`. Стенд не сбрасывается без решения владельца.

## Этап 1. Подготовка и падающие тесты

- [x] T-36001 [code] Снимки «до» восьми страниц (вход, Главная, список
  заявок, карточка заявки, канбан, задачи, база знаний, оргструктура) на
  1440 и 360 px; замеры CONTRAST и списка литералов в
  `crm-work/slice036/before/` — (NFR-877, NFR-878).
- [x] T-36002 [code] `backend/tests/test_theme.py`: каркас из четырнадцати
  проверок плана — `test_tokens_are_declared`, `test_text_pairs_meet_aa`,
  `test_menu_badge_contrast`, `test_bootstrap_variables_remapped`,
  `test_bootstrap_secondary_button_uses_tokens`,
  `test_no_literal_colors_outside_theme`, `test_no_bootstrap_blue`,
  `test_menu_active_uses_accent_bar`, `test_no_inline_style_attributes`,
  `test_stylesheet_linked_once`, `test_no_path_prefix_stylesheets`,
  `test_no_duplicate_component_selectors`, `test_type_and_space_scales`,
  `test_shadow_budget`; тесты читают CSS и шаблоны как текст; базы не требуют,
  но под pytest autouse-фикстура `valkey_clean` (`backend/tests/conftest.py:40`)
  поднимает Valkey;
  тринадцать из четырнадцати сейчас падают; `test_shadow_budget` — сторожевой,
  зелёный и до, и после (фильтров и тяжёлых теней сегодня нет) —
  (FR-1213, FR-1214, FR-1219, FR-1220, FR-1222, NFR-875, NFR-878, NFR-880).
- [x] T-36003 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-036-stage1.md`.

## Этап 2. Шаг 1 — токены, без правки шаблонов

- [x] T-36004 [code] `backend/static/theme/portal.css:5-30`: слой токенов
  из плана (нейтрали, бренд, четыре семантические тройки, радиусы, тени,
  `z-index`) и перекраска переменных Bootstrap: `--bs-card-bg`,
  `--bs-border-color-translucent`, `--bs-secondary-color`,
  `--bs-secondary-bg`, `--bs-tertiary-bg`, `--bs-primary-*`,
  `--bs-{success,danger,warning,info}-*`, `--bs-btn-focus-shadow-rgb`;
  сплошные `--bs-success/danger/warning/info` не меняются; отдельным правилом
  перекрашивается `.btn-outline-secondary` (Bootstrap задаёт его цвет
  литералом, переменная не помогает) —
  (FR-1213, FR-1214, NFR-879); `test_tokens_are_declared`,
  `test_text_pairs_meet_aa`, `test_bootstrap_variables_remapped`,
  `test_bootstrap_secondary_button_uses_tokens`.
- [x] T-36005 [code] Перевести правила файла на токены по таблице «было →
  стало»: `.btn-primary`, `.btn-outline-primary`, фокус полей, `.chip`,
  `.wizard-steps`, `.totp-secret`, `.invite-link`, `.grid-table thead th`,
  `.empty-state` (два определения — одно), `.person-photo` и
  `.person-initials`, `.card-tab`, `.cal-*`, `.kb-diff-*`,
  `.search-row[data-selected]`, датапикер — (FR-1213, FR-1215, FR-1218).
- [x] T-36006 [code] Меню и счётчик: активный пункт — подложка
  `rgba(255,255,255,.10)` и `inset`-полоска `--portal-accent`;
  `.app-menu .badge.text-bg-primary` — подложка `--portal-accent`, текст
  `--portal-navy-900`, `!important` из-за `.text-bg-primary`; проверка
  «99+» не ломает ширину — (FR-1215, FR-1216); `test_menu_badge_contrast`,
  `test_menu_active_uses_accent_bar`, `test_no_bootstrap_blue`.
- [x] T-36007 [code] Тени и `z-index` на токены: слайдер, диалог,
  датапикер, верхняя панель, колокольчик, окно поиска; прежний порядок
  уровней сохраняется — (FR-1220, NFR-880); `test_shadow_budget`.
- [ ] T-36008 [review] Независимое ревью шага 1 —
  `docs/reviews/CODE-036-stage2.md`; сравнение снимков «до/после» и
  подтверждение, что изменения ограничены перекраской.
- [ ] T-36009 [человек] Визуальная сверка шага 1 на стенде; решение —
  продолжать или поправить оттенки.

## Этап 3. Шаг 2 — видимые правки

- [x] T-36010 [code] Поверхность: `.portal-surface` и белые карточки;
  слайдер, колонка канбана, пустое состояние — один класс; печатные
  `7pt`/`8pt` — только в `@media print` — (FR-1217, FR-1219, FR-1221).
- [x] T-36011 [code] Плашки критичности: уровни списка и карточки заявки
  получают класс состояния по настраиваемому уровню; соответствие «уровень →
  класс» — в теге шаблона, не в CSS; цвет не единственный носитель —
  (FR-1218); `backend/templates/servicedesk/list/_grid.html`,
  `backend/templates/servicedesk/card/_card.html`.
- [ ] T-36012 [review] Независимое ревью шага 2 —
  `docs/reviews/CODE-036-stage3.md`.

## Этап 4. Шаг 3 — компоненты и гигиена

- [x] T-36013 [code] Один канбан: слить `backend/static/lists/board.css` и
  `backend/static/servicedesk/board.css` в общий блок темы, в фичевых файлах
  оставить отличия; колонка — `--portal-sunken` с рамкой, карточка — белая —
  (FR-1221).
- [ ] T-36014 [code] Один мобильный переход «таблица → карточка»: общий
  блок `[data-narrow="cards"]`/`[data-label]` вместо восьми копий; страницы
  получают общий атрибут разметки — (FR-1221, NFR-877).
- [x] T-36015 [code] Гигиена CSS и CSP: убрать `style=` из
  `backend/templates/servicedesk/reports/page.html:3` и
  `backend/templates/disk/settings.html:7`; вторую ссылку на `disk.css` —
  `backend/templates/_assets.html:23`; подключения стилей из `<body>` — в
  `<head>`; выбор стилей по `request.path` (`backend/templates/_assets.html:36`)
  заменить блоком `{% block page_css %}`, чтобы `/tickets/…` получал
  `servicedesk/lists.css`; повторные определения `.empty-state`,
  `.person-photo`, `.top-link`, `.grid-table thead th` — по одному —
  (FR-1221, FR-1222); `test_no_inline_style_attributes`,
  `test_stylesheet_linked_once`, `test_no_path_prefix_stylesheets`,
  `test_no_duplicate_component_selectors`.
- [ ] T-36016 [review] Независимое ревью шага 3 —
  `docs/reviews/CODE-036-stage4.md`.

## Этап 5. Шаг 4 — шкалы и экраны

- [x] T-36017 [code] Типографика и отступы: шесть ступеней вместо россыпи
  размеров; `.app-main` 24/16 px, карточка 16 px, секции 24 px; размеры вне
  шкалы удалены из экранных стилей — (FR-1219, FR-1220); `test_type_and_space_scales`.
- [ ] T-36018 [code] Главная: блок «Требует меня» (назначенные заявки и
  задачи со ссылками и счётчиками), блок «Последнее», ниже — разделы по
  группам; данные — существующими службами модулей; пустые блоки — пустым
  состоянием — (FR-1223); `backend/templates/home.html`.
- [ ] T-36019 [review] Независимое ревью шага 4 —
  `docs/reviews/CODE-036-stage5.md`.

## Этап 6. Проверка и приёмка

- [ ] T-36020 [code] Полный прогон: `python3 -m unittest discover -s tools`,
  `python3 tools/sdd.py проверить`, `python3 -m pytest backend/tests -q`
  (backend, PostgreSQL), проход в браузере 4 браузера
  (`python3 -m pytest backend/tests/e2e`); сравнение снимков «после» восьми
  страниц на 1440 и 360 px — (NFR-876, NFR-877, NFR-878).
- [ ] T-36021 [opus] Отчёт приёмки `specs/036-design-system/acceptance.md` и
  `docs/reviews/ACCEPT-036.md`: проверка каждого FR по первичным данным,
  контраст, литералы, CSP, отсутствие регрессии.
- [ ] T-36022 [человек] Подпись ADR-0036, SPEC-036, PLAN-036, TASKS-036 и
  решения по приёмке среза; `git push` — владелец.