---
id: TASKS-045
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-045
основан_на: PLAN-045 sha256:1fcc21f602ccc1af9f734a6bc56242c06beb2604811637c46372b855cf3dc4b7
подпись: Максим | 2026-12-26T15:43+03:00 | sha256:7a0d7abc5ff1f1fecaba5896ba42d04c6b2857b1e210722ed5c0a67fbe722515
---

# Задачи среза 045

Этапы идут последовательно; следующий не начинается, пока предыдущий не закрыт
независимым ревью. Внутри этапа — RED → GREEN. Общие файлы — один автор за раз:
`config/settings.py`, `apps/feedback/models.py`, миграции — этап 1;
`apps/polls/models.py` и миграция `polls 0003` — T-45002 (этап 1),
`apps/polls/services/create.py` — T-45015 (этап 4); `notify_kinds.py`/меню —
этапы 1–3 последовательно. Прогоны с общей базой — под
`crm-work/slice045/test.lock`, долгие — `systemd-run --user`, стенд не
сбрасывать. Секреты в отчётах — `***`.

## Этап 1 — каркас, права, роль и модели

- [ ] T-45001 [code] RED: модели `FeedbackItem`, `FeedbackLink`,
  `FeedbackAttachment`, `FeedbackSupport` и ограничения; `StoredFile.Purpose.
  FEEDBACK`; право `feedback.manage` только у администратора; три встроенные
  роли; меню содержит «Обратная связь» `/feedback/`; миграции `core 0028`,
  `feedback 0001`, `polls 0003` идемпотентны; прежние тесты прав/меню
  обновлены только по точным числам — `backend/tests/test_feedback_models.py`,
  `backend/tests/test_feedback_deploy.py`, `backend/tests/test_permissions.py`,
  `backend/tests/test_org_permissions.py` —
  (FR-1309, FR-1312).
- [ ] T-45002 [code] Новое приложение `apps.feedback`: `apps.py`, `models.py`,
  `urls.py`, `menu.py`, `audit_labels.py`, `notify_kinds.py`, `extensions.py`,
  иконка `templates/icons/feedback.html`, шаблоны-заглушки; регистрация в
  `INSTALLED_APPS` (в конец после `apps.collabs`) и URL; миграции
  `core 0028_feedback_permission.py`, `feedback/0001_initial.py`,
  `polls/0003_polloption_feedback.py`; `PollOption.feedback_item` SET_NULL —
  `backend/apps/feedback/`, `backend/apps/core/models/files.py`,
  `backend/apps/core/migrations/0028_feedback_permission.py`,
  `backend/apps/polls/models.py`, `backend/apps/polls/migrations/0003_polloption_feedback.py`,
  `backend/config/settings.py` — (FR-1301, FR-1308, FR-1309).
- [ ] T-45003 [code] Миграция `polls 0003` и `core 0028` проверены на стенде;
  команда/скрипт `setup_feedback_role`: идемпотентно создаёт не встроенную
  роль «Развитие портала» с `feedback.manage` и назначает её Василькову
  Максиму Владимировичу (поиск на стенде по префиксу `vasilkov@`), сохраняя
  его прежние роли; аудит без секретов — `backend/apps/feedback/management/commands/setup_feedback_role.py`,
  `crm-work/slice045/setup-role.log` — (FR-1309).
- [ ] T-45004 [review] Независимое ревью этапа 1 (модели, миграции, право,
  роль) — `docs/reviews/CODE-045-stage1.md` — (FR-1309, FR-1312).

## Этап 2 — обращения, ссылки, файлы, поддержка

- [ ] T-45005 [code] RED: создание/правка обращения только автором в статусе
  `new`, заголовок 3…200, текст 1…5000, ошибки у полей; ссылки только
  внутренние/своего хоста, до 10, опасные схемы и чужие хосты отклонены;
  вложения до 5 по 20 МБ, допустимые типы, ClamAV pending/clean/quarantine,
  доступ к файлам; поддержка одним голосом, автору запрещена, повтор не
  дублирует, снятие поддержки, сортировка; 360 px и CSP-проверки —
  `backend/tests/test_feedback_items.py`,
  `backend/tests/test_feedback_support.py`,
  `backend/tests/test_feedback_files.py` — (FR-1301…1305, NFR-908, NFR-909).
- [ ] T-45006 [code] Службы `links.py`, `items.py`, `support.py`: проверка и
  нормализация ссылок, создание/правка, смена статуса/метки/порядка с
  аудитом, переключение поддержки в транзакции; `FilePurpose("feedback")` —
  `backend/apps/feedback/services/{links,items,support}.py` — (FR-1302,
  FR-1303, FR-1305…1307, FR-1311).
- [ ] T-45007 [code] Служба вложений `files.py`: загрузка через
  `core.services.uploads`, `StoredFile` с `Purpose.FEEDBACK`,
  `FeedbackAttachment`, `scan_file`, карантин/чистый, эскизы изображений,
  выдача только чистых файлов — `backend/apps/feedback/services/files.py`,
  `backend/apps/feedback/extensions.py` — (FR-1304, NFR-908).
- [ ] T-45008 [code] Страницы и формы `/feedback/`, `/feedback/new/`,
  `/feedback/<id>/`, `/feedback/<id>/edit/`, поддержка, выдача файлов;
  шаблоны и `static/feedback/feedback.css` в стиле портала без литеральных
  цветов; подстановка текущей страницы; пустое состояние — `backend/apps/feedback/views.py`,
  `forms.py`, `urls.py`, `templates/feedback/`, `static/feedback/` — (FR-1301…1305,
  NFR-909).
- [ ] T-45009 [review] Независимое ревью этапа 2 (ссылки, файлы, поддержка,
  права) — `docs/reviews/CODE-045-stage2.md` — (FR-1301…1305, NFR-908/909).

## Этап 3 — модерация, backlog, уведомления, аудит

- [ ] T-45010 [code] RED: доступ к `/feedback/backlog/` только с
  `feedback.manage`; смена статуса и метки релиза; перемещение вверх/вниз
  сохраняет порядок; фильтры и сортировка; аудит без текста/ссылок; автору
  `feedback.status` при смене статуса, держателям права `feedback.new` о
  новом обращении; без дублей на своё действие; каталог уведомлений/подписи —
  `backend/tests/test_feedback_backlog.py` — (FR-1306, FR-1307, FR-1310,
  FR-1311).
- [ ] T-45011 [code] Служба и страницы модерации/очереди: статусы, метка
  релиза, ручной порядок, фильтры, аудит; `GET/POST /feedback/backlog/`,
  `POST /feedback/<id>/moderate/`, `POST /feedback/<id>/move/` — `backend/apps/feedback/services/items.py`,
  `views.py`, `templates/feedback/backlog.html` — (FR-1306, FR-1307, FR-1311).
- [ ] T-45012 [code] Уведомления `feedback.status` и `feedback.new` в каталоге
  (портальные, без текста/ссылок/ПДн), отправка из сервисов, подписи журнала
  в `audit_labels`, обновление точных чисел каталога — `backend/apps/feedback/notify_kinds.py`,
  `audit_labels.py`, `services/items.py`, `backend/tests/test_notify_catalog*.py` —
  (FR-1310, FR-1311, NFR-910).
- [ ] T-45013 [review] Независимое ревью этапа 3 (права, очередь, уведомления,
  аудит) — `docs/reviews/CODE-045-stage3.md` — (FR-1306, FR-1307, FR-1310,
  FR-1311, NFR-910).

## Этап 4 — опросы по предложениям

- [ ] T-45014 [code] RED: выбор 2…10 обращений, отказ вне пределов; создание
  `Poll` с одним вопросом и связанными вариантами; ручные опросы и старые
  голоса/результаты не меняются; ссылки опрос↔обращение; `/polls/new/` доступен
  с `feedback.manage` и с прежним `feed.moderate` — `backend/tests/test_feedback_polls.py`,
  регрессия `backend/tests/test_polls_pages.py` — (FR-1308, FR-1309, FR-1312).
- [ ] T-45015 [code] Расширение `polls`: `PollOption.feedback_item` (уже в
  `0003`), создание связанных вариантов в `services/create.py` обратно
  совместимо, `require_any_permission` для `new`, ссылки в результатах и
  странице опроса — `backend/apps/polls/views.py`, `services/create.py`,
  `templates/polls/` — (FR-1308, FR-1309).
- [ ] T-45016 [code] Страница `GET/POST /feedback/polls/new/` и выбор
  предложений в списке/очереди: 2…10 ids, форма с предзаполненными вариантами,
  создание через службу опросов, ошибки у формы, ссылки в карточке
  обращения — `backend/apps/feedback/services/polls.py`, `views.py`,
  `templates/feedback/poll_form.html`, `templates/feedback/list.html` —
  (FR-1308).
- [ ] T-45017 [review] Независимое ревью этапа 4 (связь опросов и
  совместимость) — `docs/reviews/CODE-045-stage4.md` — (FR-1308, FR-1309,
  FR-1312).

## Этап 5 — показ пароля на странице входа

- [ ] T-45018 [code] RED: на `/login/` у поля пароля есть кнопка-глаз
  `type="button"`, `aria-controls="id_password"`, `aria-pressed="false"`,
  доступная подпись; внешний скрипт переключает `password`/`text`, не
  отправляет форму и не сохраняет значение; CSP/тема без inline-стилей —
  `backend/tests/test_login_password_toggle.py` — (FR-1313, NFR-909).
- [ ] T-45019 [code] Реализация: разметка поля и SVG-пиктограммы в
  `backend/templates/auth/login.html`, подключение внешнего
  `backend/static/js/password-toggle.js` в `_assets.html`, стили кнопки в
  `portal.css`; браузерная проверка фокуса/клавиатуры и регрессия
  `test_login.py`, `test_theme.py` — `backend/templates/auth/login.html`,
  `backend/static/js/password-toggle.js`, `backend/static/theme/portal.css`,
  `backend/templates/_assets.html` — (FR-1313).
- [ ] T-45020 [review] Независимое ревью этапа 5 (доступность, CSP,
  безопасность входа) — `docs/reviews/CODE-045-stage5.md` — (FR-1313).

## Этап 6 — приёмка

- [ ] T-45021 [code] Стенд: миграции и команда роли; проверить, что роль
  «Развитие портала» есть, назначена Василькову М. В. и не изменила его
  прежние роли; проверить `/feedback/backlog/` и `/polls/new/` под его
  учётной записью, отсутствие доступа к модерации ленты — `crm-work/slice045/stand-check.*` —
  (FR-1309).
- [ ] T-45022 [arch] Браузерные сценарии 1–6 (создание со скриншотом и
  ссылкой, поддержка/сортировка, очередь/модерация, опрос из предложений,
  роль Василькова) и 360 px; артефакты — `crm-work/slice045/browser/` —
  (FR-1301…1313, NFR-907, NFR-909).
- [ ] T-45023 [arch] Проверка NFR-907: 500 обращений, страница по 20, p95
  открытия ≤1 с и постоянное число SQL-запросов; полный серверный прогон
  `systemd-run --user`, ворота — `crm-work/slice045/full.*`,
  `crm-work/slice045/perf.*` — (NFR-907, FR-1312).
- [ ] T-45024 [code] Отчёт приёмки — `specs/045-feedback/acceptance.md` —
  (все FR/NFR).
- [ ] T-45025 [review] Независимое ревью приёмки — `docs/reviews/ACCEPT-045.md`
  — (все).

## Точные числа и границы

- Новое право: `feedback.manage` (права +1, администратору); меню +1
  («Обратная связь», порядок 9, всего 38); уведомления +2 (`feedback.status`,
  `feedback.new`); встроенных ролей остаётся три; роль «Развитие портала» —
  не встроенная, создаётся на стенде.
- Миграции: `core 0028_feedback_permission`, `feedback 0001_initial`,
  `polls 0003_polloption_feedback`; все аддитивные.
- Не входят: комментарии к обращениям, уведомления о старте опроса, выгрузка
  CSV/XLSX, внешние трекеры, автоматическое объединение дублей.
- Показ пароля — только на `/login/`, без запоминания состояния между
  загрузками; пароль не пишется в DOM-атрибуты, журнал или URL.
- Сброс стенда — только по решению владельца; секреты в отчётах — `***`.
