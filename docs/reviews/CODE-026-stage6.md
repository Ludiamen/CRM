---
id: REV-CODE-026-stage6
вид: отчёт
статус: черновик
версия: 2
проверяет: TASKS-026 sha256:c7e763ad2025dee3094ff3ec3ec706ecf12e33d2ddc6cdb7dc6f2bfd9ee64654
исполнитель: alibaba-token-plan/qwen3.7-max
дата: 2026-12-04
---

# Круг 2

Проверяющий — **alibaba-token-plan/qwen3.7-max**, автор — DeepSeek Flash.
Фокусная проверка исправлений R1 и статуса R2 круга 1.
Прогон автора: 52 passed (announcements/feed service/home/page).

**Вердикт: годен.**

**Закрыта 1 из 2 находок. R2 принята как низкая с ограничением.
0 блокирующих / 0 важных / 1 низкая (ограничение).**

## Находка → статус

| Находка | Статус | Обоснование |
|---|---|---|
| R1 — кнопки «Править»/«Удалить» в домашней ленте не проверяют `post.service` | **закрыта** | `_cards` в `home.py` теперь `can_edit = not card.post.service and viewer_id == card.post.author_id`, `can_delete = not card.post.service and (can_edit or is_moderator)`, `photo_url=None` для service. Служебная запись не показывает кнопки автору и модератору. ✓ |
| R2 — нет конкурентного теста доставки одного `transition_id` | **принята как низкая/ограничение** | Параллельная гонка требует незакоммиченных данных/прав `crm_app` на тестовой БД. Последовательная дедупликация (`test_same_transition_after_message_removal_no_duplicate`) и частичный сбой (`test_partial_failure_chat_survives_feed_failed`) покрыты. Транзакционный алгоритм R7 плана реализован корректно (замок вне savepoint, `posted/skipped` не понижаются, каналы независимы). Это ограничение инфраструктуры, не дефект кода. ✓ |

## Что не проверялось

Код, спецификация, план, задачи и HANDOFF не менялись. Полный повторный
аудит не проводился; проверены только исправления R1 и обоснование R2.

---

# Архив круга 1: не текущий вердикт

## Независимое ревью кода этапа 6, срез 026

Автор кода — DeepSeek Flash; проверяющий — **alibaba-token-plan/qwen3.7-max**,
другое семейство. Прочитаны все изменённые файлы этапа 6, сверены
с утверждёнными SPEC-026 v2, PLAN-026 v3, TASKS-026 v2 (задачи T-26022…T-26026)
и существующим кодом портала. БД и тесты не запускались; прогоны автора
приняты как заявленные (10 + 171 + 59 + 1 passed). Ворота SDD: 0 ошибок,
инструменты 176 OK.

**Вердикт: годен.** Код корректно реализует FR-1072…FR-1077, транзакционный
алгоритм R7 плана, совместимость подписчиков и скрытие служебного автора.
Найдены **0 блокирующих / 0 важных / 2 низких** находки.

## Таблица находок

| # | Утверждение | Где проверено | Вердикт | Поправка |
|---|---|---|---|---|
| R1 | Кнопки «Править»/«Удалить» в домашней ленте не проверяют `post.service` | `backend/apps/feed/views/home.py:70–71`, `_post_head.html:1–18`; `test_feed_service_post.py` проверяет только не-автора | **Низкая** | В `_cards` добавить `not card.post.service` к `can_edit` и `can_delete`, либо вызвать `visibility.can_edit/can_delete`. Серверные действия уже отвергают служебную запись; это только косметика интерфейса |
| R2 | Нет конкурентного теста доставки одного `transition_id` двумя обработчиками | `test_announcements.py` — `test_partial_failure` покрывает частичный сбой, но не параллельную гонку | **Низкая** | Если конкурентный тест автосообщений запланирован в T-26023/T-26026 отдельным файлом — достаточно; иначе добавить сценарий «два обработчика одного перехода, один успевает `posted`, второй видит терминальный статус» |

## Подтверждено: FR-1072…FR-1077

### FR-1072: событие активации только на реальном переходе
`complete_activation` (`accounts.py:366–381`) повторно читает пользователя
под `select_for_update()`, проверяет `state != INVITED` и только тогда
переводит в `ACTIVE` и публикует `core.user_activated`. Повторный вызов
получает `AccountError("Запись уже активирована.")`. `original.refresh_from_db()`
обновляет переданный объект. Тест `test_activation_publishes_transition_id_once`
проверяет однократность события и отказ повторной активации. ✓

### FR-1073: `transition_id` в событиях
Оба действия — `dismiss` (`:262`) и `complete_activation` (`:370`) — генерируют
`uuid.uuid4()` и передают `transition_id=str(transition_id)` в `events.publish`.
`rehire` не публикует `transition_id` — это корректно: новый цикл
активации даст новый `transition_id`. Тест `test_core_events_004.py:232`
проверяет наличие `transition_id` в данных `core.user_dismissed`. ✓

### FR-1074: чат при приёме/увольнении, лента только при приёме
`_skip_reason` (`announcements.py:39–56`) для `dismiss` и канала `feed`
возвращает `False` (не включён), поэтому `on_dismissed` доставляет только
в `chat`. Для `hire` оба канала проверяются по настройкам. Тесты
`test_activation_event_announces_chat_and_feed` и
`test_dismissal_announces_chat_only` подтверждают. ✓

### FR-1075: настройки автосообщений
`AnnouncementSettings` — однорядковая модель с `UniqueConstraint(Value(1))`,
создаётся миграцией данных `0004_reports_announcements.py:13–18`.
`save_settings` (`:19–32`) читает под `select_for_update()`, пишет аудит
«было/стало». Представление `views/announcements.py` требует
`@require_permission("org.manage")`, шаблон содержит `{% csrf_token %}`.
Тест `test_settings_service_and_page` проверяет сервис, GET и POST. ✓

### FR-1076: служебная запись, скрытие автора
- `publish_service` (`posts.py:127–140`): `service=True`, `to_all=True`,
  `owner_id=None` (без непрочитанного автору).
- Шаблон `_post.html:7`: `{% if post.service %}Служебная запись{% else %}...{% endif %}`.
- Поиск `search.py:39`: `CASE WHEN p.service THEN 'Служебная запись' ELSE a.full_name END`.
- «Мои» и фильтр автора (`home.py:163,167`): `service=False`.
- `can_edit/can_delete` (`visibility.py:116,120`): `not post.service`.
- `task_source.seed` (`:43–44`): `None` для service.
- `notify_rules.decide` (`:53`): `post_author_id = None` для service;
  для like на service — пустой результат (`:74–75`).
- Комментарии и лайки разрешены: `can_comment` использует `can_see`.
- Тесты `test_feed_service_post.py` покрывают все перечисленные точки. ✓

### FR-1077: не более одного сообщения, журнал, повтор не создаёт
`AnnouncementLog` с `UniqueConstraint(transition_id, channel)` и статусами
`pending/posted/skipped/failed`. `_deliver` (`:74–102`) проверяет терминальный
статус после захвата замка. Тест `test_same_transition_after_message_removal_no_duplicate`
удаляет сообщения и повторно публикует то же событие — новые сообщения
не появляются, журнал остаётся `posted`. ✓

## Подтверждено: транзакции (R7 плана)

1. **Замок журнала вне savepoint отправки.** `select_for_update()` (`:83`)
   выполняется в области, переживающей откат внутреннего savepoint отправки
   (`:92–95`). ✓
2. **Сообщение + `posted` вместе.** Оба действия внутри одного savepoint
   (`:92–95`); при успехе фиксируются атомарно. ✓
3. **`failed` после отката.** При исключении savepoint откатывается,
   `log.refresh_from_db()` (`:99`) перечитывает строку под замком,
   затем `FAILED` записывается (`:100–101`). ✓
4. **Конкуренция / IntegrityError.** `get_or_create` обёрнут в savepoint
   (`:76–82`); `IntegrityError` ловится, строка перечитывается
   `select_for_update().get()`. ✓
5. **Каналы независимы.** Каждый канал — отдельный вызов `_deliver`
   со своим `transaction.atomic()`. Ошибка одного не откатывает другой.
   Тест `test_partial_failure_chat_survives_feed_failed` подтверждает. ✓
6. **`posted/skipped` не понижаются.** Проверка терминального статуса
   (`:84–85`) возвращает управление до попытки отправки. ✓

## Подтверждено: регрессии ядра

1. **Повторное чтение пользователя.** `dismiss` (`:256`) и
   `complete_activation` (`:367`) — `select_for_update().get(pk=user.pk)`. ✓
2. **`refresh_from_db`.** `original.refresh_from_db()` после транзакции
   в обоих действиях (`:273`, `:381`). ✓
3. **Подписчики увольнения.** `notify.cleanup.on_dismissed` и
   `knowledge.subscriptions.on_user_dismissed` — обе сигнатуры расширены
   `transition_id=None, **_` (`cleanup.py:18`, `subscriptions.py:24`).
   Тест `test_core_events_004.py` (59 passed) подтверждает отсутствие
   ошибок подписчиков (`_no_subscriber_errors`). ✓
4. **Увольнение/возврат.** `test_user_dismissed_event_published_with_user_and_actor`
   и `test_user_rehired_event_published_with_user_and_actor` проходят;
   `transition_id` не мешает старым подписчикам. ✓

## Подтверждено: лента без регрессии

- Обычные записи: `publish` не изменён, `visible_posts` не фильтрует
  `service` (служебные видны всем через `to_all=True`).
- Комментарии и лайки служебных записей разрешены (`can_comment` = `can_see`).
- Ночная очистка по сроку ленты не затронута (общий `retention`).
- Прогоны автора: 171 passed (feed posts/home/page/search/comments/likes). ✓

## Подтверждено: ПДн и права

- `_message` (`:35–36`) использует только `user.full_name` — ФИО без
  должности, отдела, телефона или email. ✓
- CSRF: `{% csrf_token %}` в шаблоне настроек (`:6`). ✓
- Права: `@require_permission("org.manage")` на представлении настроек. ✓
- Аудит настроек без текста сообщений, только флаги «было/стало». ✓

## Подтверждено: тесты

- **Реальные проверки:** тесты используют настоящие модели
  (`AnnouncementLog`, `AnnouncementSettings`, `Post`, `Message`),
  настоящую шину (`events.publish` + `django_capture_on_commit_callbacks`),
  настоящие сервисы (`accounts.complete_activation`, `people.dismiss`).
- **Нет ложных зелёных:** каждый assert проверяет конкретное состояние
  (наличие/отсутствие сообщения, статус журнала, видимость записи).
- **Нет кода этапа 7:** рабочих отчётов, схемы, напоминаний и связанных
  моделей/сервисов в изменениях этапа 6 нет. ✓
- **`test_missing_apps_skip_channels`:** `monkeypatch` на `apps.is_installed`
  проверяет пропуск при отсутствии приложений. ✓

## Что не проверялось

- Серверные тесты, миграции, конкурентные прогоны на БД и браузер
  не запускались; вердикт основан на статическом анализе кода и
  заявленных прогонах автора.
- Повторный полный аудит эталонного дистрибутива и прежних срезов
  не проводился.
- Нагрузка и объём журнала `AnnouncementLog` не оценивались.
- Шаблоны `_post_head.html` и `_post.html` проверены по grep-выборке;
  полный рендеринг в браузере не выполнялся.

Изменён только этот отчёт. Код, спецификация, план, задачи и HANDOFF
не менялись; коммит, подпись, push и операции со стендом не выполнялись.
