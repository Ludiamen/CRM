---
id: TASKS-046
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-046
основан_на: PLAN-046 sha256:cbde59d5eef4161fb265fe717575b9615adbc53e9cef600c3ae0ffc5e2686d0e
подпись: Максим | 2026-12-27T14:53+03:00 | sha256:b979000250f0afc87753924ce277b525232c120ed8f9b0c3627f3ac6fde40ce1
---

# Задачи среза 046

Этапы идут последовательно; следующий начинается после ревью предыдущего.
Внутри этапа — RED → GREEN. Общие файлы — один автор за раз:
`apps/feedback/models.py`, миграции `feedback` — этап 1;
`apps/feedback/services/comments.py`, `views.py`, `urls.py`,
`templates/feedback/item.html`, `static/feedback/feedback.css` — этап 2;
`notify_kinds.py`, `audit_labels.py` — этап 1. Секреты в отчётах — `***`.

## Этап 1 — модель, миграция, каталог и журнал

- [ ] T-46001 [code] RED: модель `FeedbackComment` и ограничения/индекс,
  миграция `feedback 0002_feedback_comments` только добавляет таблицу; новый
  вид уведомления `feedback.comment` (order 83, портальный, без текста/ПДн);
  подписи журнала `feedback.comment_added`/`edited`/`deleted` и объект
  `feedback.comment`; точные числа каталога обновлены только по числу +1 —
  `backend/tests/test_feedback_comments.py`,
  `backend/tests/test_feedback_deploy.py`, `backend/tests/test_notify_catalog.py`,
  `backend/tests/test_notify_catalog_2.py`, `backend/tests/test_notify_prefs.py`,
  `backend/tests/test_kb_boundaries.py`, `backend/tests/test_collabs_deploy.py`,
  `backend/tests/test_messenger_deploy.py`, `backend/tests/test_zabbix_deploy.py`,
  `backend/tests/test_messenger_notify_2.py` — строку `feedback.comment`
  (order 83) вставлять после messenger-блока (80–82) — (FR-1318, FR-1319,
  FR-1321).
- [ ] T-46002 [code] Реализация: `FeedbackComment` в `apps/feedback/models.py`,
  миграция `feedback/0002_feedback_comments.py`, вид `feedback.comment` в
  `notify_kinds.py`, подписи в `audit_labels.py`; меню, права, роли,
  `StoredFile` и `POINTS` не меняются —
  `backend/apps/feedback/models.py`,
  `backend/apps/feedback/migrations/0002_feedback_comments.py`,
  `backend/apps/feedback/notify_kinds.py`,
  `backend/apps/feedback/audit_labels.py` — (FR-1318, FR-1319, FR-1321).
- [ ] T-46003 [code] Миграция `feedback 0002` проверена на тестовой БД и
  стенде; каталог уведомлений и подписи журнала прошли ворота и точные тесты;
  число видов 69 → 70, новых прав/меню/cron нет —
  `backend/tests/test_feedback_comments.py`,
  `backend/tests/test_notify_catalog.py` — (FR-1318, FR-1321).
- [ ] T-46004 [review] Независимое ревью этапа 1 (модель, миграция, каталог,
  журнал) — `docs/reviews/CODE-046-stage1.md` — (FR-1318, FR-1319, FR-1321).

## Этап 2 — служба, страницы и интерфейс комментариев

- [ ] T-46005 [code] RED: добавление комментария активным сотрудником, текст
  strip 1…2000 и ошибки у поля (`comment_empty`/`comment_too_long`); правка и
  удаление только своего неудалённого; чужой 403; модератор с
  `feedback.manage` удаляет чужой; удалённый нельзя править; мягкое удаление
  оставляет серую запись без текста; гость 403; уведомления автору обращения и
  держателям права без себя/дублей и без текста; журнал без текста/ПДн/ссылок;
  карточка с 1 и 50 комментариями с одинаковым числом SQL; 360 px/CSP/токены —
  `backend/tests/test_feedback_comments.py`,
  регрессия `backend/tests/test_theme.py` — (FR-1314…1320, NFR-911…913).
- [ ] T-46006 [code] Служба `apps/feedback/services/comments.py`: `add`, `edit`,
  `remove`, `notify_comment`; валидация текста, права, мягкое удаление, аудит
  без текста, уведомление после фиксации —
  `backend/apps/feedback/services/comments.py` — (FR-1315…1319).
- [ ] T-46007 [code] Страницы и формы: добавить/изменить/удалить комментарий,
  redirect с якорем, ошибки у поля, карточка с блоком «Обсуждение»
  (автор/время/«изменено»/серая запись), стили в `feedback.css` без
  inline-скриптов и цветов вне токенов, 360 px —
  `backend/apps/feedback/views.py`, `urls.py`,
  `backend/templates/feedback/item.html`,
  `backend/static/feedback/feedback.css` — (FR-1314, FR-1316, FR-1317,
  FR-1320).
- [ ] T-46008 [review] Независимое ревью этапа 2 (служба, права, уведомления,
  журнал, интерфейс) — `docs/reviews/CODE-046-stage2.md` — (FR-1314…1320,
  NFR-911…913).

## Этап 3 — приёмка

- [ ] T-46009 [code] Стенд: миграция `feedback 0002`, пересборка `web`,
  `web-heavy`, `nginx`; проверка добавления комментария, правки, удаления
  модератором и уведомлений под разными учётными записями;
  `crm-work/slice046/stand-check.*` — (FR-1314…1318).
- [ ] T-46010 [arch] Браузерный проход: комментарии в карточке, уведомление
  автору/модератору, правка/удаление, 360 px; артефакты —
  `crm-work/slice046/browser/` — (FR-1314…1320, NFR-913).
- [ ] T-46011 [arch] Замер NFR-911: карточка с 50 комментариями, число SQL не
  растёт, p95 ≤1 с; полный серверный прогон в исправленном окружении;
  артефакты — `crm-work/slice046/perf.*`, `crm-work/slice046/full.*` —
  (NFR-911, FR-1321).
- [ ] T-46012 [code] Отчёт приёмки — `specs/046-feedback-comments/acceptance.md` —
  (все FR/NFR); независимое ревью — `docs/reviews/ACCEPT-046.md` — (все).

## Точные числа и границы

- Каталог уведомлений: **69 → 70** (`feedback.comment`, order 83); права,
  меню, роли, `StoredFile.Purpose`, `POINTS`, cron и `polls` не меняются.
- Миграция: только `feedback 0002_feedback_comments` (новая таблица).
- Не входят: вложения/реакции в комментариях, ветки и `@`-упоминания, история
  правок и восстановление удалённого, внешние каналы `feedback.comment`,
  изменение обращения при комментарии.
- Сброс стенда — только по решению владельца; секреты в отчётах — `***`.
