---
id: PLAN-047
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-047, CONST, TGT-ARCH, TGT-NFR
основан_на: SPEC-047 sha256:fb6fb4606d857c63cd62947fd9bb2c1ad0ff5924766b3bdcc6e3068bb1b89c4f
подпись: Максим | 2026-12-28T10:07+03:00 | sha256:bf1e50d2661059f9398962c10c15d7ac85719abb9050617e95d15d537afec1ef
---

# План среза 047: уведомления о старте опроса по предложениям

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | вид и отправка в `apps.polls`; модели `feedback` не импортируются, авторы читаются через ORM-связь `feedback_item__author_id` | нет |
| права и минимум доступа | уведомление не меняет доступ; получатели — авторы обращений и держатели `feedback.manage` | нет |
| аудит-изменений | новых событий нет; `poll.created` не меняется | нет |
| пдн-152фз | текст/url/object_ref без названий и текстов обращений, вариантов и ФИО | нет |
| секреты-в-коде | секретов нет; в отчётах `***` | нет |
| sql-только-параметры | ORM, без сырого SQL | нет |
| тест-на-требование | FR-1322…1326 и NFR-914…915 закрыты тестами/артефактами | нет |
| стек | Django 5.2, PostgreSQL, существующие пакеты; миграций нет | нет |

## Технический контекст

- `backend/apps/polls/apps.py` — `PollsConfig.ready()` регистрирует `menu` и
  `audit_labels`; добавить регистрацию `notification_kinds`.
- `backend/apps/polls/models.py` — `Poll`, `PollQuestion`, `PollOption`
  (`feedback_item` FK на `feedback.FeedbackItem`, SET_NULL), `PollBallot`,
  `PollVote`.
- `backend/apps/polls/services/create.py` — `create_poll(author, *,
  title, anonymity, ends_at=None, questions=()) -> Poll`; после транзакции и
  аудита добавить вызов уведомления.
- `backend/apps/feedback/services/polls.py` — создание опроса из обращений
  вызывает `polls.services.create.create_poll`.
- `backend/apps/polls/views.py` — `/polls/new/` (ручные опросы) также идёт
  через `create_poll`.
- `backend/apps/core/services/permissions.py` — `users_with("feedback.manage")`.
- `backend/apps/notify/services/dispatch.py` — `create(kind_code, drafts)`,
  `Draft(user_id, text, url, object_ref)`.
- Каталог уведомлений и точные числа: `backend/tests/test_notify_catalog.py`,
  `test_notify_catalog_2.py`, `test_notify_prefs.py`, `test_kb_boundaries.py`,
  `test_collabs_deploy.py`, `test_messenger_deploy.py`,
  `test_zabbix_deploy.py`, `test_messenger_notify_2.py`,
  `test_feedback_comments.py`.

## Модель данных

Изменений схемы нет; новая миграция не создаётся. Используются существующие
`PollOption.feedback_item` и `Notification`/`Delivery` из `apps.notify`.

## Контракты

### Вид уведомления `polls.notify_kinds`

- `notification_kinds()` возвращает один `NotificationKind`:
  `code="polls.feedback_started"`, `title="Новый опрос по предложениям"`,
  `module="Опросы"`, `default_channels=("portal",)`, `order=84`,
  `external_text="Новый опрос по предложениям"`, `channels=None`.
- Каталог уведомлений: **70 → 71**; order 84 идёт после `feedback.comment`
  (83) и перед `core.*` (110+).

### Служба `polls.services.notifications`

- `feedback_poll_started(poll, actor) -> list[int]` — если `apps.notify` не
  установлен, вернуть `[]`; одним запросом получить
  `PollOption.objects.filter(question__poll=poll, feedback_item__isnull=False)
  .values_list("feedback_item__author_id", flat=True)`; если авторов нет —
  вернуть `[]` без уведомлений. Получатели: множество авторов +
  `permissions.users_with("feedback.manage")`, без `actor.pk`; собрать по
  одному `Draft` на `pk` в порядке возрастания: текст
  `"Новый опрос по предложениям"`, `url=f"/polls/{poll.pk}/"`,
  `object_ref=f"polls.poll:{poll.pk}"`; вызвать `dispatch.create(
  "polls.feedback_started", drafts)` один раз и вернуть ids.
- `create_poll(...)` после `transaction.atomic()` вызывает
  `notifications.feedback_poll_started(poll, author)`; при исключении создания
  до вызова уведомления дело не доходит; ручной опрос без `feedback_item`
  возвращает `[]`.

### Существующие маршруты

- `/polls/new/`, `/polls/<id>/`, `/polls/<id>/vote/` и
  `/feedback/polls/new/` не меняют поведение и контракты. (FR-1326)

## Интеграции

Внешних систем нет. Уведомление портальное, создаётся существующим
`dispatch.create`; почта/Telegram/MAX не включаются по умолчанию. ПДн и
содержимое обращений в уведомление не попадают.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1322 | `backend/tests/test_poll_notifications.py` (каталог, order 84, модуль, портальный вид), `test_notify_catalog.py` |
| FR-1323 | `test_poll_notifications.py` (авторы + модераторы, без автора опроса, дубли, автор-модератор) |
| FR-1324 | `test_poll_notifications.py` (ручной опрос без уведомлений, ошибка создания без уведомлений, один Draft на получателя) |
| FR-1325 | `test_poll_notifications.py` (текст, url, object_ref, отсутствие названий/текстов обращений/ФИО) |
| FR-1326 | регрессия `test_feedback_polls.py`, `test_polls_*`, `test_notify_catalog*`, `test_notify_prefs.py`, `test_kb_boundaries.py`, точные числа +1; полный прогон |
| NFR-914 | `test_poll_notifications.py` (нет текста/ПДн в Notification), проверка `poll.created` |
| NFR-915 | `test_poll_notifications.py` (число SQL не зависит от числа обращений / один запрос авторов) |

## Задачи по этапам

1. **Вид, служба, отправка (T-47001…T-47003).** RED-тесты вида и отправки,
   реализация `notify_kinds.py`, `services/notifications.py`, вызов из
   `create_poll`, обновление точных чисел каталога; независимое ревью этапа.
2. **Приёмка (T-47004…T-47007).** Стенд и браузерная проверка сценария
   (опрос из обращений → уведомления в `/me/notifications/`), полный прогон,
   отчёт `specs/047-poll-notifications/acceptance.md`, ревью
   `docs/reviews/ACCEPT-047.md`.

## Риски

- **Дубли уведомлений** — автор обращения может быть и модератором: получатели
  дедуплицируются по `pk`; отдельный тест.
- **Ручные опросы** — при отсутствии связанных обращений служба выходит без
  уведомлений; регрессия ручного опроса.
- **Утечка содержимого** — текст/url/object_ref содержат только идентификатор
  опроса; тест на отсутствие названий/текстов обращений и ФИО.
- **Точные числа каталога** — новый вид меняет 70 → 71 и счётчики push в
  `test_notify_catalog_2.py`; обновлять только точные числа.
