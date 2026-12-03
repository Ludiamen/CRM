---
id: PLAN-024
вид: план
статус: утверждён
версия: 5
зависит_от: SPEC-024, CONST, REF-MOD-TASK-SOURCE, REF-MOD-TASKS
основан_на: SPEC-024 sha256:06e36ec2dfca25f7632bc4415053d8f38ef6ccca7e186d6e83d5998fe32fb787
подпись: Максим | 2026-12-02T21:31+03:00 | sha256:d396c2d9cabbeeebcdf1218142ef956640e5fad17da59626bb1576be9de8f648
подпись: Максим | 2026-12-03T01:51+03:00 | sha256:501bf1f4182449fbfacc9481379f49edb5a79835fc5fad8da0e1f7d80a6f9d9c
подпись: Максим | 2026-12-03T14:19+03:00 | sha256:501bf1f4182449fbfacc9481379f49edb5a79835fc5fad8da0e1f7d80a6f9d9c
---

# План среза 024: задача из записи ленты или сообщения чата

**Цель:** реализовать CAP-91 по SPEC-024: три точки входа (запись,
комментарий, сообщение чата), копия текста и адреса в задачу, связь
`source_type` + `source_id` без внешнего ключа, блок «Источник» в карточке,
аудит и отметка о задаче в источнике. Файлы не копируются, новых прав нет.

**Архитектура:** источник хранится в `tasks.Task` двумя полями; модуль
задач не импортирует ленту и мессенджер. Предзаполнение и справка идут
через новые точки расширения ядра `task_source_seed` и
`task_source_brief`: каждый зарегистрированный провайдер обслуживает свои
типы и возвращает `None` для чужих, вызов идёт по всем провайдерам до
первого непустого результата. Отметку ставит подписчик шины
`core.events` на событие `tasks.task_source_created` после фиксации
задачи. Кнопки в ленте и чате — обычные ссылки на
`/tasks/new/?source_type=…&source_id=…`; посторонние приложения
не импортируют задачи.

**Стек:** Django, PostgreSQL, Django templates, HTMX, Playwright.
Новых внешних зависимостей нет.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение и обоснование |
|---|---|---|
| модуль-приложение | `tasks` не импортирует `feed`/`messenger`; обмен через точки расширения и шину ядра | нет |
| задачи не обходят SPEC-009 | создание идёт через `tasks.create`; права назначения, видимость и архив не переопределяются | нет |
| лента и чат не расширяются | видимость источника проверяется их же функциями; отметка не даёт доступа к переписке | нет |
| тест-на-требование | P1…P16 → этап → тест в разделе «Проверка» | нет |
| пдн-152фз | копия с открытыми почтой/телефоном не создаётся; журнал и ошибки без текста источника | нет |
| интеграции-через-адаптеры | внешних систем нет | нет |

## Технический контекст

- `backend/apps/tasks/models.py` — `Task`, `TaskFile`, `TaskMember`;
  последняя миграция `0009_task_links`.
- `backend/apps/tasks/services/tasks.py` — `create` уже обёрнут
  `@transaction.atomic` (`:114–115`): проверки, запись задачи и членов,
  аудит `tasks.created`, событие `tasks.task_created`, напоминание
  и уведомление.
- `backend/apps/tasks/services/access.py` — `can_set_task`, `visible`,
  `can_edit_fields`, архив группы.
- `backend/apps/tasks/services/card.py`, `views/pages.py` (`new_page`,
  `?ticket=` как образец), `views/actions.py` (`create`, `_form`),
  `templates/tasks/new.html`, `templates/tasks/_card.html`, `urls.py`.
- `backend/apps/core/extensions.py` — `POINTS`, `Draft`;
  `core.events.publish` — после фиксации транзакции, в отдельной
  транзакции, исключения подписчика изолированы.
- `config/settings.py:30` — `PORTAL_URL`; абсолютные адреса строятся от
  него (`apps/core/services/links.py:28`).
- `backend/apps/feed` — `Post` (в том числе `event_title`), `FeedComment`,
  `visible_posts`, `comments.add/edit/delete/list_for/enrich`,
  `comments.post_for_comment`, `posts.delete`.
- `backend/apps/messenger` — `Message` (`is_system`), `members.get_chat`
  и `visible_chats`, `messages.send/edit/delete`, `unread`
  (системные сообщения не считаются), `live`.
- `backend/apps/core/services/permissions.py` — `has_permission` для
  показа кнопок в ленте и чате.
- `backend/apps/core/services/text.py`, `feed/services/text.py`,
  `messenger/services/text.py` — общий renderer ссылок; он распознаёт
  только `http`, `https`, `mailto`.

## Модель данных

- `tasks.Task` (миграция `tasks 0010_task_source` после `0009_task_links`):
  - `source_type` — `CharField(20, blank=True, default="")`, значения
    `feed.post`, `feed.comment`, `im.message`;
  - `source_id` — `PositiveIntegerField(null=True)`;
  - `CheckConstraint`: тип пуст и номер пуст, либо тип из белого списка
    и номер больше нуля — `tasks_source_pair_chk` (21 знак);
    условие писать так, чтобы NULL не проходил через UNKNOWN.
- `feed.FeedComment` (миграция `feed 0003_service_comment`):
  - `service` — `BooleanField(default=False)`.
- `core.extensions.POINTS` — добавить `task_source_seed`,
  `task_source_brief`; ядро не импортирует приложения.
- `tasks.stand.TABLES` не меняется: новых таблиц нет; поля источника
  удаляются вместе с задачей, служебные комментарии — штатным сбросом
  ленты, сообщения — мессенджера.
- Миграции `feed` и `tasks` — `makemigrations --check` по обоим
  приложениям чист; общий дрейф `instructions` не трогаем.

## Контракты

- `GET /tasks/new/?source_type=<тип>&source_id=<номер>` — форма с
  предзаполнением; требуются `tasks.use` и видимый источник; иначе
  страница отказа без различия «нет» и «нельзя».
- `POST /tasks/new/` — скрытые поля `source_type`/`source_id` из формы;
  несут пару через отправку и повторную отрисовку после ошибки;
  `forms.py`/`actions.create` маршрутизируют POST с парой в
  `sources.create`, без пары — прежний путь. Неполная, нечисловая,
  переполненная пара и одновременные `ticket` и source отклоняются с
  понятной ошибкой; источник при ошибке назначения, срока или группы
  не теряется и повторно проверяется при следующем submit.
- Карточка `/tasks/<id>/` — блок «Источник»; справка через
  `task_source_brief`, без новых прав.
- Провайдеры точек — функции единой формы:
  - `seed(actor, source_type, source_id) -> dict | None` — `None`, если
    тип не обслуживается провайдером или источник не виден; словарь
    `{"type", "id", "title", "text", "path"}`, где `path` — внутренний
    адрес (`/feed/12/`) без имени хоста;
  - `brief(actor, task) -> dict | None` — `{"label", "path"}`, `None`
    для чужого типа или недоступного источника.
  - `sources.seed`/`sources.brief` перебирают зарегистрированные
    провайдеры по порядку и берут первый непустой результат; порядок
    регистрации на результат не влияет.
- `apps.tasks.services.sources`:
  - `TYPES = ("feed.post", "feed.comment", "im.message")`;
  - `copy_fields(seed)` — название: `event_title` для события или первая
    непустая строка текста, сжатые пробелы, до 300 знаков; описание:
    абсолютный адрес (`PORTAL_URL` + `path`), пустая строка, текст,
    всего не больше 10 000 с многоточием; запасные названия по типу;
  - `pdn_found(*texts)` — открытые EMAIL/PHONE по шаблонам ядра
    (`core.services.pdn_patterns`), без импорта ленты; проверяются
    название источника, текст и заголовок события **до** обрезки;
  - `create(actor, source_type, source_id, **fields)` — внешняя
    транзакция: повторный `seed`, проверка ПДн, `tasks.create` с полями
    источника в первичной записи `Task`, аудит `tasks.source_created`
    (тип и номер); событие `tasks.task_source_created` публикуется после
    фиксации. Отказ — без задачи, без аудита источника и без отметки.
- `apps.tasks.services.tasks.create` — новые параметры
  `source_type=""`, `source_id=None`; пара записывается в первичный
  `Task.objects.create` до аудита и событий; правила назначения, группа,
  состав, напоминание и `tasks.assigned` не меняются.
- `apps.tasks.services.events` — `source_created(task)` публикует
  `tasks.task_source_created` с `source_type`, `source_id`, `task_id`,
  `author_id`. В локальной шине событие публикуется один раз на задачу;
  outbox и повторная доставка не вводятся, поэтому идемпотентность
  отметки не обещается.
- `apps.feed.services.task_source`:
  - `seed` — `feed.post`: `visible_posts` и чтение записи; `feed.comment`:
    один запрос `FeedComment` + `core.Comment` по `comment_id`, затем
    проверка видимости его `post`; удалённый комментарий не находится;
  - `brief` — та же проверка исходного объекта, адрес `/feed/<post>/`
    или `/feed/<post>/#c<comment>`, иначе `None`;
  - `mark(**event)` — служебный комментарий «Создана задача №N» со
    ссылкой `PORTAL_URL + /tasks/N/` от имени создателя; перед записью
    заново проверяется исходный объект (запись или комментарий)
    и видимость записи; ошибки логируются с номером задачи, задача
    не откатывается.
- `apps.messenger.services.task_source`:
  - `seed` — канонические `members.get_chat(actor, chat_id)` и сообщение
    (`select_related("chat")`); отдельных копий правил видимости нет —
    собственное правило участия не вводится. `brief` и `mark`
    используют те же `get_chat` и проверку исходного сообщения;
  - `brief` — каноническая проверка, адрес `/messenger/chats/<chat>/#m<id>`,
    иначе `None`;
  - `mark(**event)` — системное сообщение «Создана задача №N» со ссылкой;
    перед записью заново проверяются чат (`get_chat`) и исходное
    сообщение (не мягко удалено); ошибки логируются с номером задачи.
- `apps.feed.services.comments` — новый `add_service(post, author, text)`:
  запись `core.Comment` и `FeedComment(service=True)` в одной транзакции,
  вектор поиска и живое обновление ленты; без упоминаний, расчёта
  аудитории и уведомлений; `list_for`/`enrich` передают `service`,
  `can_edit_comment`/`can_delete_comment` для служебной записи ложно,
  шаблон помечает её «Служебная запись».
- `apps.messenger.services.messages` — новый `send_system(chat, text)`:
  `Message(is_system=True, author=None)`, вектор поиска, `last_message_at`,
  сброс кэша непрочитанного и живое обновление; без уведомлений
  (системные сообщения исключены из счётчиков непрочитанного).
- Подписки: `feed/apps.py` и `messenger/apps.py` регистрируют два
  провайдера и подписчика `tasks.task_source_created`.
- Журнал: `tasks.source_created` с типом и номером источника; текст,
  название источника и данные автора не пишутся. Запись `tasks.created`
  не меняется.
- Уведомления задач — прежние `tasks.assigned` с одной ссылкой; новых
  видов нет; служебный комментарий не создаёт уведомлений ленты.

## Порядок блокировок

1. Создание идёт через `tasks.create`: при группе — разделяемый ключ
   групп до строки группы (как сейчас), затем строка группы.
2. Своей блокировки источник не требует: проверка видимости читает
   ленту/чат без записи; гонка с удалением источника даёт мёртвую
   ссылку, которую блок «Источник» показывает как недоступную.
3. Отметка ставится после фиксации задачи, в отдельной транзакции
   подписчика; общих блокировок с созданием задачи нет.
4. Служебный комментарий и системное сообщение пишутся своими
   службами в отдельных транзакциях после задачи.

## Протокол подсчёта запросов

- **NFR-791 (создание).** `CaptureQueriesContext` вокруг вызова
  `sources.create` и вокруг `tasks.create` с теми же actor, исполнителем,
  группой, составом, сроком и уведомлениями; кэши прогреты одинаково.
  Фазы считаются раздельно: (1) синхронные SQL сервиса до выхода из
  транзакции; (2) callback `on_commit`. Измерение фазы 1 идёт в
  `django.test.TestCase`, где тест уже обёрнут внешней транзакцией:
  `captureOnCommitCallbacks(execute=False)` удерживает поставленные
  callbacks в очереди до конца теста, их список проверяется непустым
  и выполняется отдельной фазой после закрытия `CaptureQueriesContext`.
  Доказательство реального commit идёт в управляемом нетранзакционном
  окружении по образцу `tests/test_task_links_races.py`: `migrate` и
  точечная очистка созданной синтетики, сервис работает через `default`.
  Штатный `TransactionTestCase` неприменим: схему создаёт `crm_owner`,
  а приложение работает под `crm_app` без прав на очистку таблиц.
  В этом окружении проверяется только факт вызова отметки шиной;
  граница бюджета считается в `TestCase` с внешней транзакцией.
  Отдельно фиксируются транзакционные команды (BEGIN/COMMIT/SAVEPOINT/
  RELEASE) и вложенная savepoint от `tasks.create`; в лимит они
  не входят, но указываются в отчёте строкой. Результат — три строки
  (запись, комментарий, сообщение), состав запросов и дельта к baseline.
  Метрика — по решению владельца (SPEC-024, п. 9): не больше четырёх
  запросов чтения источника и одной записи аудита; транзакционные
  команды и подписчики в лимит не входят и перечисляются отдельной
  строкой. Для чата канонический `get_chat` даёт до четырёх чтений
  (сообщение с чатом, цепочка узлов оргструктуры, настройки мессенджера,
  сам чат) и одну запись аудита — это и есть бюджет п. 9;
  для ленты чтений меньше. Превышение — остановка и вопрос владельцу,
  а не подмена метрики исполнителем.
- **NFR-788 (карточка и список).** Карточка задачи с источником
  и без него: 1 и 100 источников в базе; отдельно spy на провайдера
  (вызван ровно один раз) и счётчик SQL. Список задач — без вызовов
  провайдера и без роста числа запросов. Форма — один `seed` на GET
  и один на POST.
- Замеры оформляются отчётом `crm-work/slice024/load/measure.log`
  с командами и сырыми числами.

## Этапы

### 1. Модель, миграции, точки расширения — FR-1027

- `Task.source_type`/`source_id`, ограничение пары; миграция
  `tasks 0010_task_source`.
- `FeedComment.service`, миграция `feed 0003_service_comment`;
  `list_for`/`enrich`, `can_edit_comment`/`can_delete_comment`
  и шаблон учитывают признак; `add_service` создаёт служебную запись
  без упоминаний и уведомлений.
- `POINTS`: `task_source_seed`, `task_source_brief`.
- `messages.send_system`; `unread` уже исключает системные сообщения.
- RED: `tests/test_task_source_models.py` — `test_pair_both_or_none`
  (включая NULL и пустой тип), `test_type_whitelist`,
  `test_default_empty_source`, `test_service_comment_not_editable`
  (через сервис), `test_service_comment_not_counted_in_mentions`.
- GREEN: модели, службы, миграции, `makemigrations --check`.

### 2. Сервис источника, копия и ПДн — FR-1029…FR-1032, FR-1036, NFR-786, NFR-791

- `services/sources.py`: типы, перебор провайдеров `seed`/`brief`,
  `copy_fields` с абсолютным адресом, `pdn_found` по названию и тексту
  до обрезки, `create` во внешней транзакции, аудит
  `tasks.source_created`, событие.
- `services/tasks.create` принимает пару и пишет её в первичной записи.
- RED: `tests/test_task_source_service.py`:
  `test_seed_requires_visible_source`,
  `test_provider_dispatch_both_orders_and_disabled_module`,
  `test_unknown_type_rejected`,
  `test_copy_title_event_and_first_line`,
  `test_copy_description_absolute_url_and_limit`,
  `test_fallback_titles_by_type`,
  `test_pdn_in_title_and_event_title_blocked`,
  `test_pdn_beyond_truncation_blocked`,
  `test_create_is_atomic_on_failure`,
  `test_source_audit_has_type_and_id_without_text`,
  `test_no_task_file_or_attachment_link`,
  `test_observers_not_copied_from_source`,
  `test_assignee_rules_unchanged`,
  `test_archive_group_rejected`,
  `test_creation_query_budget_by_type` (с тестовым провайдером — только
  unit-оболочка; интеграционный прогон бюджета — этап 3).
- `tests/test_task_source_races.py` пишется здесь с тестовыми
  провайдерами и доказывает атомарность оболочки: удаление записи между
  проверкой и commit; удаление комментария; мягкое удаление сообщения;
  отзыв участия в чате; отзыв доступа к записи (`viewer`-кэш
  не маскирует). Интеграционный GREEN на настоящих `visible_posts`
  и `get_chat` — этап 3, после регистрации провайдеров.
- GREEN: сервисы, тесты; этап не закрывает интеграционные гонки
  и бюджет по подменам.

### 3. Провайдеры ленты и чата, отметки — FR-1034, FR-1035, NFR-787

- `feed/services/task_source.py`: `seed`, `brief`, `mark`; отметка
  проверяет исходный комментарий или запись заново; адрес задачи
  абсолютный (`PORTAL_URL`); регистрация в `feed/apps.py`.
- `messenger/services/task_source.py`: `seed`, `brief`, `mark`
  через `send_system`; повторная проверка чата и сообщения; регистрация.
- Интеграционные ворота этапа: повторный прогон
  `tests/test_task_source_races.py` и `test_creation_query_budget_by_type`
  на настоящих провайдерах и канонической видимости; без них этап
  не закрывается.
- RED: `tests/test_task_source_marks.py` —
  `test_feed_comment_marked_once_per_task`,
  `test_feed_mark_skips_deleted_post`,
  `test_feed_mark_skips_deleted_comment`,
  `test_chat_system_message_created`,
  `test_chat_mark_skips_deleted_chat`,
  `test_chat_mark_skips_deleted_message`,
  `test_mark_failure_keeps_task_and_logs_task_id`,
  `test_mark_text_has_link_not_title`,
  `test_assigned_notification_has_one_link`,
  `test_failure_leaves_no_audit_notification_or_mark`,
  `test_task_delete_keeps_mark`,
  `test_source_edit_does_not_change_copy`,
  `test_service_comment_has_no_feed_notification`,
  `test_messenger_system_message_not_in_unread`.
- GREEN: провайдеры, службы отметок, подписки, тесты.

### 4. Форма, карточка и точки входа — FR-1028, FR-1033, NFR-788…NFR-790

- `templates/tasks/new.html`: скрытые `source_type`/`source_id`;
  `views/pages.py` и `views/actions.py` маршрутизируют POST с парой,
  повторная отрисовка сохраняет пару и введённые поля; конфликт
  `ticket` + source и невалидная пара отклоняются.
- Карточка: блок «Источник» через `brief` — вид и настоящий `<a href>`
  либо заглушка; описание с абсолютным адресом выводится через urlize
  без inline-обработчиков; шаблон `templates/tasks/_source.html`,
  внешний `static/tasks/source.css` при необходимости; 360 px.
- Лента: ссылка «Создать задачу» у видимой записи (без заглушки) и
  у видимого комментария при `tasks.use`; адрес строкой.
- Мессенджер: пункт «Создать задачу» в меню видимого сообщения при
  `tasks.use` — и в обычном `_message.html`, и в live-шаблоне
  `_frame_message.html`; live-группировка получателей (`live._variants`)
  учитывает `tasks.use`, чтобы одно сообщение не отдавало HTML первого
  зрителя читателям с другими правами. Системная отметка отображается
  в обоих шаблонах с подписью «Системная запись» и ссылкой.
- RED: `tests/test_task_source_views.py` — `test_form_prefilled`,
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
  `test_feed_buttons_only_for_visible_source`,
  `test_messenger_button_only_for_member`,
  `test_live_button_respects_tasks_use_both_orders`,
  `test_live_system_mark_renders_in_frame_template`,
  `test_no_source_leak_in_html_and_errors`,
  `test_360_and_external_css`.
- GREEN: представления, шаблоны, ссылки, CSS.

### 5. Браузер, нагрузка и приёмка — NFR-789…NFR-791

- `backend/tests/e2e/test_t24_task_source.py`: задача из записи,
  из комментария, из сообщения чата; блок «Источник»; потеря доступа;
  ПДн; 360 px; ссылка в отметке.
- Замер по протоколу выше на 1/100 источниках; отчёт
  `crm-work/slice024/load/measure.log`.
- Сброс стенда после трёх типов: поля источника уходят с задачей,
  служебные комментарии — сбросом ленты, сообщения — мессенджера;
  новых таблиц нет.
- Полный серверный прогон, браузеры Chromium/Firefox/Edge/Яндекс,
  приёмка `specs/024-task-from-source/acceptance.md`.
- Команды: `pytest backend/tests/test_task_source_*.py backend/tests/test_task_*.py`
  и отдельно `backend/tests/test_tasks_*` (прежние тесты задач,
  маской `test_task_*` не покрываются), затем `test_feed_*` и
  `test_messenger_*`. Длительные прогоны — `systemd-run --user` с
  `*.status`/`*.log`/`*.exit`, последовательно под общей блокировкой.

## Проверка

| Проверка | Требование | Этап | Тест |
|---|---|---|---|
| P1 | FR-1027 | 1 | `test_task_source_models.py::test_pair_both_or_none`, `::test_type_whitelist`, `::test_default_empty_source` |
| P2 | FR-1028 | 2, 4 | `test_form_prefilled`, `test_submit_from_rendered_form_keeps_source`, `test_form_without_permission_denied`, `test_feed_buttons_only_for_visible_source`, `test_messenger_button_only_for_member`, `test_live_button_respects_tasks_use_both_orders` |
| P3 | FR-1029 | 2 | `test_copy_title_event_and_first_line`, `test_copy_description_absolute_url_and_limit`, `test_fallback_titles_by_type`, `test_no_task_file_or_attachment_link`, `test_observers_not_copied_from_source` |
| P4 | FR-1030 | 2, 3 | `test_seed_requires_visible_source`, `test_form_unknown_source_denied_same_as_hidden`, `test_task_source_races.py::test_delete_post_during_create_one_outcome`, `::test_delete_comment_during_create_one_outcome` (unit — этап 2, интеграционный — этап 3) |
| P5 | FR-1031 | 2 | `test_pdn_in_title_and_event_title_blocked`, `test_pdn_beyond_truncation_blocked`, `test_create_is_atomic_on_failure` |
| P6 | FR-1032 | 2, 4 | `test_assignee_rules_unchanged`, `test_archive_group_rejected`, `test_provider_dispatch_both_orders_and_disabled_module` |
| P7 | FR-1033 | 3, 4 | `test_card_source_block_link_and_placeholder`, `test_card_without_provider_still_renders` |
| P8 | FR-1034 | 3 | `test_feed_comment_marked_once_per_task`, `test_chat_system_message_created`, `test_mark_text_has_link_not_title`, `test_live_system_mark_renders_in_frame_template`, `test_assigned_notification_has_one_link` |
| P9 | FR-1035 | 3 | `test_feed_mark_skips_deleted_post`, `test_feed_mark_skips_deleted_comment`, `test_chat_mark_skips_deleted_message`, `test_task_delete_keeps_mark`, `test_source_edit_does_not_change_copy` |
| P10 | FR-1036 | 2 | `test_source_audit_has_type_and_id_without_text` |
| P11 | NFR-786 | 2 | `test_create_is_atomic_on_failure`, `test_failure_leaves_no_audit_notification_or_mark`, `test_pdn_in_title_and_event_title_blocked` |
| P12 | NFR-787 | 3 | `test_mark_failure_keeps_task_and_logs_task_id` |
| P13 | NFR-788 | 4 | `test_form_seed_once_and_query_budget`, `test_card_query_budget_at_1_and_100_sources`, `test_card_provider_called_once_and_query_budget`, `test_list_no_provider_and_constant_queries` |
| P14 | NFR-789 | 2, 4 | `test_seed_requires_visible_source`, `test_form_unknown_source_denied_same_as_hidden`, `test_no_source_leak_in_html_and_errors`, `test_card_without_provider_still_renders` |
| P15 | NFR-790 | 4, 5 | `test_360_and_external_css`, `test_card_source_block_link_and_placeholder`; E2E `test_t24_task_source.py::test_360_source_block` |
| P16 | NFR-791 | 2, 3, 4, 5 | `test_creation_query_budget_by_type` (unit — этап 2, интеграционный — этап 3); `test_card_provider_called_once_and_query_budget` (этап 4); замер `crm-work/slice024/load/measure.log` (этап 5) |

## Риски

- **Гонка «создание против удаления источника»** — источник проверяется
  до записи и не блокируется на всё время транзакции; допустимый исход —
  задача с мёртвой ссылкой, блок показывает «недоступен». Повторная
  проверка при отказе и при отметке обязательна; частичной записи быть
  не должно.
- **Утечка закрытого источника** — отказ и карточка не различают «нет»
  и «нельзя»; блок не показывает название/адрес недоступного источника;
  копия остаётся содержимым задачи по решению владельца (SPEC-024, п. 8).
- **Отметка не должна откатывать задачу** — подписчик в шине ловит свои
  исключения; провайдер пишет в лог номер задачи, без текста.
- **Служебный комментарий** — новый признак `service` меняет выдачу
  комментариев; проверяются отказы правки/удаления, отсутствие
  уведомлений и живое обновление; старые тесты ленты обновляются.
- **Системное сообщение чата** — существующие счётчики уже исключают
  системные; проверяется, что новая запись не создаёт уведомлений и
  не увеличивает непрочитанное.
- **Ссылки в тексте** — renderer ленты и чата знает только абсолютные
  `http(s)`; поэтому в описании и отметках используются абсолютные адреса
  от `PORTAL_URL`, а карточка выводит адрес источника отдельным `<a>`;
  проверяется настоящий `href` и экранирование.
- **CSP** — новые стили только внешним файлом; ссылки — обычные `<a>`,
  без inline-обработчиков.
- **Регрессия формы задачи и карточки** — новые ветки только при наличии
  источника; без источника число запросов и поведение не меняются.
- **ПДн** — проверяется всё копируемое, включая `event_title`, до
  обрезки; адрес источника не проверяется, только название и текст.
- **Бюджет запросов** — если по протоколу NFR-791 недостижим, работа
  останавливается и вопрос выносится владельцу; лимит не подменяется
  удобным подсчётом.
