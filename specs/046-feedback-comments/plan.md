---
id: PLAN-046
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-046, CONST, TGT-ARCH, TGT-NFR
основан_на: SPEC-046 sha256:0059c7cef89e13349b89a28432615f061a222fcfbf427b793dcf2191b05772ec
подпись: Максим | 2026-12-27T14:53+03:00 | sha256:cbde59d5eef4161fb265fe717575b9615adbc53e9cef600c3ae0ffc5e2686d0e
---

# План среза 046: комментарии к обращениям обратной связи

**Цель:** добавить в карточку обращения плоские комментарии с правкой,
мягким удалением, портальным уведомлением и журналом без текста.

**Архитектура:** модель `FeedbackComment` и служба `feedback.services.comments`
в существующем `apps.feedback`; представления добавляют/правят/удаляют
комментарий и возвращают на карточку; шаблон карточки показывает блок
«Обсуждение». Уведомление `feedback.comment` регистрируется в существующем
каталоге, журнал — в существующих `audit_labels`.

**Стек:** Django 5.2, PostgreSQL, HTMX, Bootstrap/портальная тема; новых
зависимостей нет.

**Спека:** `specs/046-feedback-comments/spec.md`.

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | `FeedbackComment` и служба комментариев внутри `apps.feedback`; другие приложения не импортируют `feedback` | нет |
| права и минимум доступа | добавить может активный сотрудник; правит только автор; удаляет автор или `feedback.manage`; гость получает отказ | нет |
| аудит-изменений | события `feedback.comment_added/edited/deleted` без текста, ПДн и ссылок; русские подписи | нет |
| пдн-152фз | уведомления и журнал без текста комментария/обращения, ссылок и ПДн | нет |
| секреты-в-коде | секретов нет; в отчётах только `***` | нет |
| sql-только-параметры | ORM без сырого SQL; авторы комментариев загружаются `select_related` | нет |
| тест-на-требование | FR-1314…1321 и NFR-911…913 закрыты тестами/замером/артефактом | нет |
| стек | Django 5.2, PostgreSQL 17, HTMX 2, существующие пакеты | нет |

## Технический контекст

- `backend/apps/feedback/models.py` — `FeedbackItem`, `FeedbackLink`,
  `FeedbackAttachment`, `FeedbackSupport`; миграция `feedback 0001_initial`.
- `backend/apps/feedback/services/` — `errors.py` (`FeedbackError`),
  `items.py` (создание/модерация/уведомления `feedback.new`,
  `feedback.status`), `support.py`, `polls.py`.
- `backend/apps/feedback/views.py` — `card`, `new_item`, `edit_item`,
  `support_item`, `backlog`; `urls.py` с `app_name = "feedback"`.
- `backend/templates/feedback/item.html` — карточка обращения; блоки описания,
  ссылок, вложений, поддержки, связанных опросов.
- `backend/static/feedback/feedback.css` — стиль раздела в токенах темы.
- `backend/apps/feedback/notify_kinds.py` — `feedback.status` (order 78),
  `feedback.new` (order 79), оба портальные, без внешних каналов.
- `backend/apps/feedback/audit_labels.py` — действия и виды объектов обратной
  связи; `backend/apps/core/services/audit.py` — `audit.record`.
- `backend/apps/core/services/permissions.py` — `has_permission`,
  `users_with("feedback.manage")`, `require_permission`.
- Тесты каталога уведомлений и точных чисел:
  `backend/tests/test_notify_catalog.py`, `test_notify_catalog_2.py`,
  `test_notify_prefs.py`, `test_feedback_deploy.py`, `test_audit.py`.

## Модель данных

### Новая модель `feedback.FeedbackComment`

- `item` — FK `feedback.FeedbackItem`, `on_delete=models.CASCADE`,
  `related_name="comments"`.
- `author` — FK `core.User`, `on_delete=models.PROTECT`, `related_name="+"`.
- `text` — `models.TextField()`; проверка длины 1…2000 выполняется службой.
- `created_at` — `DateTimeField(default=timezone.now)`.
- `edited_at` — `DateTimeField(null=True, blank=True)`.
- `deleted_at` — `DateTimeField(null=True, blank=True)`.
- `Meta`: `default_permissions = ()`, `ordering = ("created_at", "id")`,
  индекс `feedback_comment_item_idx` по `("item", "created_at", "id")`.

### Миграция

`backend/apps/feedback/migrations/0002_feedback_comments.py` — `CreateModel`
и индекс; зависимость `("feedback", "0001_initial")`; других изменений схемы
нет. Обратная миграция удаляет таблицу.

### Точные числа

- Каталог уведомлений: **69 → 70** (`feedback.comment`, order 83, после
  `messenger.*` 80–82).
- Права, меню, `StoredFile.Purpose`, `POINTS`, cron и роли не меняются.
- Новое действие журнала: три (`feedback.comment_added`,
  `feedback.comment_edited`, `feedback.comment_deleted`), объект
  `feedback.comment`.

## Контракты

### Страницы и действия

- `GET /feedback/<int:item_id>/` — карточка с блоком «Обсуждение»
  (`data-feedback-comments`): список комментариев в порядке создания, формы
  добавления/правки/удаления; авторы загружаются одним
  `select_related("author")`. (FR-1314, FR-1320)
- `POST /feedback/<int:item_id>/comments/` — активный сотрудник, поле `text`;
  успех → redirect на `/feedback/<item_id>/#feedback-comment-<id>`; ошибка
  длины → карточка 200 с ошибкой у поля `text`; гость → 403; нет обращения →
  404. (FR-1315, FR-1321)
- `POST /feedback/comments/<int:comment_id>/edit/` — только автор и только
  неудалённый комментарий; поле `text`; успех → redirect на карточку с
  якорем; иначе 403/404; ошибка длины → карточка 200 с ошибкой у поля.
  (FR-1316, FR-1317)
- `POST /feedback/comments/<int:comment_id>/delete/` — автор или держатель
  `feedback.manage`; только неудалённый комментарий; мягко ставит
  `deleted_at`; успех → redirect на карточку с якорем; иначе 403/404.
  (FR-1316, FR-1317)

### Служба `apps/feedback/services/comments.py`

- `MAX_TEXT = 2000`.
- `add(user, item, text, *, host="") -> FeedbackComment` — валидирует текст
  (strip, 1…2000, `FeedbackError("comment_empty"|"comment_too_long", "text",
  ...)`), создаёт комментарий, пишет аудит `feedback.comment_added` без
  текста, после фиксации отправляет уведомление `feedback.comment`.
- `edit(user, comment, text) -> FeedbackComment` — только автор и
  `deleted_at is None` (иначе `PermissionDenied`), валидирует текст, ставит
  `edited_at=timezone.now()`, пишет аудит `feedback.comment_edited` без текста;
  уведомлений не шлёт.
- `remove(user, comment, *, moderator=False) -> FeedbackComment` — автор или
  `feedback.manage` (иначе `PermissionDenied`), только неудалённый; ставит
  `deleted_at=timezone.now()`, пишет аудит `feedback.comment_deleted` с
  `after={"item": comment.item_id, "by_moderator": bool}` без текста;
  уведомлений не шлёт.
- `notify_comment(comment)` — черновики `Draft` получателям: автор обращения +
  `permissions.users_with("feedback.manage")`, исключая автора комментария и
  дубли по pk; текст «Новый комментарий к обращению», url
  `/feedback/<item_id>/`, object_ref `feedback.item:<item_id>`.

### Уведомление и журнал

- `notify_kinds.py`: `NotificationKind(code="feedback.comment",
  title="Новый комментарий к обращению", module="Обратная связь",
  default_channels=("portal",), order=83,
  external_text="Новый комментарий к обращению")`, `channels=None`.
- `audit_labels.py`: действия `feedback.comment_added` («Комментарий
  добавлен»), `feedback.comment_edited` («Комментарий изменён»),
  `feedback.comment_deleted` («Комментарий удалён»), `object_types`
  `feedback.comment` («комментарий обращения»).
- Шаблон карточки: секция `<section data-feedback-comments>` со списком
  `id="feedback-comment-<id>" data-feedback-comment="<id>"`, серой записью
  `data-comment-deleted` без текста, отметкой `data-comment-edited`, формами с
  `data-comment-form`,
  `data-comment-edit-form`, `data-comment-delete-form`; текст выводится
  экранированно (`linebreaksbr`), без inline-скриптов/стилей.

### Существующие модули

- `notify.services.kinds` автоматически видит новый вид через точку
  `notification_kinds`; настройки каналов — существующая таблица.
- `notify.services.dispatch.create` — портальная доставка; текст и url не
  содержат текста комментария/обращения и ПДн.
- `core.services.audit` — запись событий; `audit.view` — доступ к журналу.

## Интеграции

Внешних систем нет. Уведомления — существующий диспетчер (канал `portal`,
внешние каналы не включены по умолчанию); почта, Telegram/MAX и Zabbix не
затрагиваются. ПДн: в уведомления и журнал не попадают текст комментария,
текст обращения, ссылки и вложения.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1314 | `backend/tests/test_feedback_comments.py` (порядок, автор, время, «изменено», серое состояние); браузерный сценарий |
| FR-1315 | `test_feedback_comments.py` (добавление, границы 1/2000/2001, ошибки у поля, гость 403) |
| FR-1316 | `test_feedback_comments.py` (правка/удаление своего, чужой 403, модератор удаляет чужой, удалённый нельзя править) |
| FR-1317 | `test_feedback_comments.py` (мягкое удаление, текст отсутствует в разметке/журнале/уведомлениях) |
| FR-1318 | `test_feedback_comments.py` (получатели, self/дубли, текст и url без содержимого), `test_feedback_deploy.py` |
| FR-1319 | `test_feedback_comments.py` (три события, подписи, отсутствие текста/ПДн, `audit.view`) |
| FR-1320 | `test_feedback_comments.py`, `test_theme.py`, браузер 360 px |
| FR-1321 | регрессия `test_feedback_*`, `test_notify_catalog*.py`, `test_notify_prefs.py`, `test_kb_boundaries.py`, полный прогон |
| NFR-911 | `test_feedback_comments.py` (число SQL на карточке с 1 и 50 комментариями одинаково; p95 на стенде) |
| NFR-912 | `test_feedback_comments.py` (экранирование, отсутствие текста в журнале/уведомлениях, CSRF-маршруты) |
| NFR-913 | `test_feedback_comments.py` / `test_theme.py`, браузерный проход 360 px |

## Задачи по этапам

1. **Модель, миграция, каталог, журнал (T-46001…T-46004).** Тесты модели,
   миграции, нового вида уведомления и подписей журнала; реализация
   `FeedbackComment`, `feedback 0002_feedback_comments`, `feedback.comment` и
   `audit_labels`; точные числа каталога. Ревью этапа 1.
2. **Служба, страницы, интерфейс (T-46005…T-46008).** RED-тесты добавления,
   границ, прав, правки/удаления, уведомлений и аудита; служба `comments.py`,
   представления/маршруты, секция «Обсуждение» в карточке, стили и 360 px;
   регрессия `test_feedback_*`. Ревью этапа 2.
3. **Приёмка (T-46009…T-46012).** Применение миграции на стенде, браузерный
   проход (добавление, уведомление, правка, удаление модератором, 360 px),
   NFR-911 замер, отчёт `specs/046-feedback-comments/acceptance.md`,
   независимое ревью `docs/reviews/ACCEPT-046.md`.

## Риски

- **Текст в журнале/уведомлениях** — утечка содержимого комментария: отдельные
  тесты на отсутствие текста в `AuditEvent` и `Notification`, запись только
  идентификаторов.
- **Права на удаление** — модератор не должен править чужой текст, только
  удалять; чужая правка всегда 403.
- **N+1 на карточке** — авторы комментариев подтягиваются
  `select_related("author")`; тест на число запросов.
- **Точные числа каталога** — новый вид меняет ожидания `69 → 70` и количество
  строк в `test_notify_prefs.py`/`test_kb_boundaries.py`; обновлять только
  точные числа, не ослабляя проверки.
- **CSP и 360 px** — без inline-стилей/скриптов, только внешний
  `feedback.css` с токенами темы.
