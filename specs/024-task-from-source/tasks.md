---
id: TASKS-024
вид: задачи
статус: черновик
версия: 1
зависит_от: PLAN-024
основан_на: PLAN-024 sha256:d396c2d9cabbeeebcdf1218142ef956640e5fad17da59626bb1576be9de8f648
---

# Задачи среза 024: задача из записи ленты или сообщения чата

Этапы последовательны, общий файл — один автор. Каждый этап: RED по точным
селекторам, реализация, GREEN, независимое ревью, коммит. Прогоны БД —
под общей блокировкой `crm-work/slice024/test.lock`; длинные —
`systemd-run` со статусом, логом и кодом выхода. Сброс стенда — только по
решению владельца. Данные синтетические.

Решения владельца: копия текста и адреса — содержимое задачи (SPEC-024,
п. 8); бюджет NFR-791 — до 4 чтений источника и 1 запись аудита, команды
транзакции и подписчики отдельно (п. 9). Источник — `source_type` +
`source_id` без FK. Новых прав нет.

## Этап 1. Модель, миграции, точки расширения и служебные записи

- [ ] T-24001 [code] `apps/tasks/models.py`: `source_type`
  `CharField(20, blank, default="")`, `source_id`
  `PositiveIntegerField(null=True)`, `CheckConstraint`
  `tasks_source_pair_chk` (пусто/пусто либо тип из белого списка
  и номер > 0; NULL не проходит); миграция `tasks 0010_task_source`
  после `0009_task_links`. `tests/test_task_source_models.py`:
  `test_pair_both_or_none`, `test_type_whitelist`,
  `test_default_empty_source`, `test_no_default_permissions` — (FR-1027).
- [ ] T-24002 [code] `apps/feed/models.py`: `FeedComment.service`
  `BooleanField(default=False)`; миграция `feed 0003_service_comment`.
  `apps/feed/services/comments.py`: `add_service(post, author, text)` —
  `core.Comment` + `FeedComment(service=True)` в одной транзакции,
  вектор поиска и живое обновление; без упоминаний, аудитории
  и уведомлений; `list_for`/`enrich` передают `service`;
  `can_edit_comment`/`can_delete_comment` для служебной записи ложны;
  `comments.edit/delete` её отклоняют. `templates/feed/_comment.html` —
  пометка «Служебная запись», без кнопок правки/удаления.
  `tests/test_task_source_models.py::test_service_comment_not_editable`,
  `::test_service_comment_not_counted_in_mentions`;
  обновить точные списки `tests/test_feed_*`, если они фиксируют права.
- [ ] T-24003 [code] `apps/messenger/services/messages.py`:
  `send_system(chat, text)` — `Message(is_system=True, author=None)`,
  вектор поиска, `last_message_at`, сброс кэша непрочитанного, живое
  обновление, без уведомлений; `templates/messenger/_message.html`
  и `_frame_message.html` показывают подпись «Системная запись».
  `tests/test_task_source_models.py::test_system_message_without_author`,
  `tests/test_messenger_*::test_system_message_not_in_unread`
  (существующее правило не ломается).
- [ ] T-24004 [code] `apps/core/extensions.py`: точки
  `task_source_seed`, `task_source_brief` в `POINTS`;
  `apps/tasks/stand.py` не меняется (новых таблиц нет).
- [ ] T-24005 [arch] Ворота: `tests/test_task_source_models.py
  tests/test_tasks_models.py tests/test_tasks_stand.py
  tests/test_feed_models.py tests/test_messenger_models.py`;
  `makemigrations tasks feed --check --dry-run`; ревью и коммит.

## Этап 2. Сервис источника, копия, ПДн и аудит

- [ ] T-24006 [code] `apps/tasks/services/sources.py`: `TYPES`,
  `seed`/`brief` с перебором провайдеров (чужой тип → `None`),
  `copy_fields` (название: `event_title` события или первая непустая
  строка до 300; описание: абсолютный адрес от `PORTAL_URL`, пустая
  строка, текст, всего до 10 000 с многоточием; запасные названия по
  типу), `pdn_found(*texts)` по EMAIL/PHONE ядра до обрезки,
  `create` во внешней транзакции: повторный `seed`, ПДн, `tasks.create`
  с полями источника, аудит `tasks.source_created` (тип и номер),
  событие `tasks.task_source_created` после фиксации. Инъекция
  провайдера для тестов — через `extensions`.
  `tests/test_task_source_service.py`:
  `test_seed_requires_visible_source`,
  `test_provider_dispatch_both_orders_and_disabled_module`,
  `test_unknown_type_rejected`,
  `test_copy_title_event_and_first_line`,
  `test_copy_description_absolute_url_and_limit`,
  `test_fallback_titles_by_type`,
  `test_pdn_in_title_and_event_title_blocked`,
  `test_pdn_beyond_truncation_blocked`,
  `test_create_is_atomic_on_failure`,
  `test_failure_leaves_no_audit_notification_or_mark`,
  `test_source_audit_has_type_and_id_without_text`,
  `test_no_task_file_or_attachment_link`,
  `test_observers_not_copied_from_source`,
  `test_assignee_rules_unchanged`,
  `test_archive_group_rejected` — (FR-1029…FR-1032 / FR-1036 /
  NFR-786).
- [ ] T-24007 [code] `apps/tasks/services/tasks.py` и `events.py`:
  `create` принимает `source_type=""`, `source_id=None` и пишет пару
  в первичном `Task.objects.create`; `source_created(task)` публикует
  `tasks.task_source_created` с `source_type`, `source_id`, `task_id`,
  `author_id`. Существующие права, группа, состав, напоминание и
  `tasks.assigned` не меняются. `tests/test_task_source_service.py::
  test_create_keeps_existing_rules`, `::test_source_event_after_commit`.
- [ ] T-24008 [code] `tests/test_task_source_races.py` (отдельные
  соединения, управляемые барьеры, точные исходы):
  `test_delete_post_during_create_one_outcome`,
  `test_delete_comment_during_create_one_outcome`,
  `test_soft_delete_message_during_create_one_outcome`,
  `test_membership_revoked_during_create_one_outcome`,
  `test_post_hidden_during_create_one_outcome` (viewer-кэш
  не маскирует) — (FR-1030 / NFR-786).
- [ ] T-24009 [arch] Замер бюджета NFR-791 по протоколу плана:
  `CaptureQueriesContext` вокруг `sources.create` и `tasks.create`
  с одинаковыми параметрами, фазы до commit и callbacks отдельно
  (`TestCase` + `captureOnCommitCallbacks(execute=False)`, затем
  `TransactionTestCase` только для факта отметки), транзакционные
  команды отдельной строкой; три типа источника; отчёт
  `crm-work/slice024/load/measure.log`. Тест
  `test_creation_query_budget_by_type` — (NFR-791). Ворота:
  `tests/test_task_source_service.py tests/test_task_source_races.py
  tests/test_tasks_*`; ревью и коммит.

## Этап 3. Провайдеры ленты и чата, отметки

- [ ] T-24010 [code] `apps/feed/services/task_source.py`: `seed`
  (`feed.post` — `visible_posts`; `feed.comment` — один запрос
  `FeedComment`+`core.Comment` по номеру, затем видимость его записи),
  `brief` (та же проверка исходного объекта, адрес `/feed/…`),
  `mark` — служебный комментарий «Создана задача №N» со ссылкой
  `PORTAL_URL + /tasks/N/` от имени создателя; повторно проверяются
  исходный комментарий или запись и видимость записи; ошибки
  логируются с номером задачи. Регистрация в `apps/feed/apps.py`.
  `tests/test_task_source_marks.py`:
  `test_feed_comment_marked_once_per_task`,
  `test_feed_mark_skips_deleted_post`,
  `test_feed_mark_skips_deleted_comment`,
  `test_mark_text_has_link_not_title`,
  `test_service_comment_has_no_feed_notification`,
  `test_assigned_notification_has_one_link` — (FR-1034 / NFR-787).
- [ ] T-24011 [code] `apps/messenger/services/task_source.py`: `seed`
  через канонический `members.get_chat` и сообщение
  (`select_related("chat")`), `brief` — та же проверка и адрес
  `/messenger/chats/<chat>/#m<id>`, `mark` — `send_system` после
  повторной проверки чата и сообщения; ошибки логируются с номером
  задачи. Регистрация в `apps/messenger/apps.py`.
  `tests/test_task_source_marks.py::test_chat_system_message_created`,
  `::test_chat_mark_skips_deleted_chat`,
  `::test_chat_mark_skips_deleted_message`,
  `::test_mark_failure_keeps_task_and_logs_task_id`,
  `::test_task_delete_keeps_mark`,
  `::test_source_edit_does_not_change_copy`, а также матрица видимости
  `test_seed_requires_visible_source` для личного/группового/отдела/
  общего чата, выключенного общего и скрытых состояний пользователя.
- [ ] T-24012 [arch] Ворота: `tests/test_task_source_marks.py
  tests/test_feed_* tests/test_messenger_* tests/test_tasks_*`; ревью
  и коммит.

## Этап 4. Форма, карточка и точки входа

- [ ] T-24013 [code] Форма и карточка: `templates/tasks/new.html` —
  скрытые `source_type`/`source_id`; `views/pages.py` и
  `views/actions.py` маршрутизируют POST с парой в `sources.create`,
  при ошибке повторно отрисовывают форму с парой и введёнными полями;
  конфликт `ticket` + source и невалидная пара отклоняются; одинаковый
  отказ для отсутствующего и невидимого источника. Карточка: блок
  «Источник» (`templates/tasks/_source.html`) с видом и настоящим
  `<a href>` либо заглушкой без адреса; описание с абсолютным адресом
  выводится через `urlize` при autoescape; без inline-обработчиков;
  `static/tasks/source.css`; 360 px.
  `tests/test_task_source_views.py`:
  `test_form_prefilled`,
  `test_submit_from_rendered_form_keeps_source`,
  `test_resubmit_after_validation_error_keeps_source`,
  `test_ticket_and_source_conflict`,
  `test_invalid_source_pair_rejected`,
  `test_form_without_permission_denied`,
  `test_form_unknown_source_denied_same_as_hidden`,
  `test_post_creates_task_with_source`,
  `test_card_source_block_link_and_placeholder`,
  `test_card_without_provider_still_renders`,
  `test_card_provider_called_once_and_query_budget`,
  `test_no_source_leak_in_html_and_errors`,
  `test_360_and_external_css` — (FR-1028 / FR-1033 / NFR-788…NFR-790).
- [ ] T-24014 [code] Кнопки: лента — «Создать задачу» у видимой записи
  (без заглушки, при `tasks.use`) и у видимого комментария;
  мессенджер — пункт в меню видимого сообщения при `tasks.use`
  в `_message.html` и live `_frame_message.html`; live-группировка
  `live._variants` учитывает `tasks.use`, чтобы HTML не переиспользовался
  между читателями с разными правами. `tests/test_task_source_views.py::
  test_feed_buttons_only_for_visible_source`,
  `::test_messenger_button_only_for_member`,
  `::test_live_button_respects_tasks_use_both_orders`,
  `::test_live_system_mark_renders_in_frame_template`.
- [ ] T-24015 [arch] Ворота: `tests/test_task_source_views.py
  tests/test_tasks_card_section.py tests/test_tasks_edit.py
  tests/test_tasks_list.py tests/test_feed_* tests/test_messenger_*
  tests/test_date_field.py tests/test_permissions.py`; ревью и коммит.

## Этап 5. Браузер, нагрузка, приёмка

- [ ] T-24016 [code] Playwright `backend/tests/e2e/test_t24_task_source.py`:
  `test_task_from_post`, `test_task_from_comment`,
  `test_task_from_chat_message`, `test_source_block_and_link`,
  `test_after_source_access_lost`, `test_pdn_blocked`,
  `test_360_source_block` — четыре браузера.
- [ ] T-24017 [arch] Сброс стенда после трёх типов: поля источника
  уходят с задачей, служебные комментарии — сбросом ленты, сообщения —
  мессенджера; новых таблиц нет. Тест сброса: `tests/test_tasks_stand.py`
  и `tests/test_feed_stand.py` с точечными проверками.
- [ ] T-24018 [arch] Полный серверный прогон
  `systemd-run --user --unit=crm-full-024` с
  `crm-work/slice024/{full.log,full.status,full.exit}`; браузеры
  Chromium/Firefox/Edge/Яндекс; приёмка
  `specs/024-task-from-source/acceptance.md`; SDD и tools-тесты.
  Регрессии точно: `tests/test_tasks_*.py tests/test_task_*.py
  tests/test_feed_*.py tests/test_messenger_*.py
  tests/test_audit*.py tests/test_permissions.py`; перед повтором
  проверить существующий процесс/статус; HANDOFF.
