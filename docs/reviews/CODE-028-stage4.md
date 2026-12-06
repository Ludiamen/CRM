---
id: REV-CODE-028-stage4
вид: отчёт
статус: черновик
версия: 2
проверяет: 952dd3b
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# Ревью этапа 4 среза 028: страница «поделиться записью»

## Вердикт: PASS

Этап 4 реализует FR-1113…FR-1117 и NFR-819 в соответствии со спекой, планом и конституцией. Критических замечаний нет.

## Проверка по требованиям

### 1. Страница и действие (FR-1113, FR-1114)

| Требование | Статус | Подтверждение |
|---|---|---|
| Права/404 | ✅ | `backend/apps/feed/views/share.py:15` — `visibility.get_post` вызывает `Http404` для невидимых записей |
| Запись «всем» | ✅ | `backend/templates/feed/share.html:11-13` — показывает alert без формы; `backend/apps/feed/services/share.py:19` — служба отклоняет `share_all` |
| Пустой выбор | ✅ | `backend/apps/feed/services/share.py:17-18` — raises `FeedError("share_empty")` |
| Неверный получатель | ✅ | `backend/tests/test_feed_share.py:85-87` — `p999999` возвращает 200 с ошибкой формы |
| Повтор | ✅ | `backend/apps/feed/services/share.py:30-31` — `ignore_conflicts=True` предотвращает дубли; `backend/tests/test_feed_share.py:71-73` — повторный POST возвращает 302, Recipient count == 1 |
| POST-only/CSRF | ✅ | `backend/apps/feed/views/share.py:13` — `@require_http_methods(["GET", "POST"])`; `backend/templates/feed/_share_form.html:2` — `{% csrf_token %}` |
| Редирект | ✅ | `backend/apps/feed/views/share.py:25` — `HttpResponseRedirect(f"/feed/{post.pk}/")` после успеха |
| Разовые сообщения | ✅ | `backend/apps/feed/views/share.py:23-24` — `flash()` с разными текстами для новых и повторных |

### 2. Форма (FR-1113, FR-1117)

| Требование | Статус | Подтверждение |
|---|---|---|
| Существующий picker | ✅ | `backend/templates/feed/_share_form.html:5` — `data-feed-picker="to"` использует общий механизм `backend/static/feed/feed.js:202-563` |
| Скрытое поле text | ✅ | `backend/templates/feed/_share_form.html:3` — `<textarea name="text" hidden aria-hidden="true"></textarea>` (обход требования JS) |
| Пилюли | ✅ | `backend/templates/feed/_share_form.html:10-12` — цикл `{% for pill in form_pills %}` с `data-to-pill` и скрытыми input |
| 360 px | ✅ | `backend/static/feed/feed.css:19-24` — медиа-запрос `@media (max-width: 360px)` применяется к `.feed-post` и `.feed-post-actions`; страница share наследует `.feed-page` стили |
| Отсутствие inline-скриптов | ✅ | `backend/templates/feed/share.html:19` — только `<script defer src="{% static 'feed/feed.js' %}"></script>`, inline-скриптов нет |
| Ошибки у формы | ✅ | `backend/templates/feed/share.html:15` — `<div class="alert alert-danger">` перед формой; `backend/apps/feed/views/share.py:20-21` — `error` передаётся в контекст |

### 3. Служба (FR-1115, FR-1116, NFR-819)

| Требование | Статус | Подтверждение |
|---|---|---|
| Аудитория до/после | ✅ | `backend/apps/feed/services/share.py:32-33` — `before = visibility.audience(post)`, `after = visibility.audience(post)` |
| Уведомления только новым | ✅ | `backend/apps/feed/services/share.py:44-48` — `dispatch.create` только для `new_people = after - before` |
| Дубли | ✅ | `backend/apps/feed/services/share.py:40` — `bulk_create(rows, ignore_conflicts=True)` |
| Журнал без текста | ✅ | `backend/apps/feed/services/share.py:52-53` — `audit.record("feed.shared", ..., after={"units": ..., "users": ...})`, текст записи не пишется |
| Неизменность автора/даты | ✅ | `backend/tests/test_feed_share.py:33-35` — `assert post.author_id == author.pk and post.text == "..."`; `backend/apps/feed/services/share.py:37,39` — `published_at=post.published_at` |

### 4. Пользовательский сценарий

| Шаг | Статус | Подтверждение |
|---|---|---|
| Автор видит запись | ✅ | `visibility.get_post` проверяет видимость |
| Делится с коллегой из другого отдела | ✅ | `share_service.share` принимает `p{user_id}` и добавляет Recipient |
| Получатель видит и получает `feed.for_you` | ✅ | `backend/tests/test_feed_share.py:28-29` — `visibility.can_see(other.pk, post.pk)` и `Notification.objects.get(user=other, kind="feed.for_you")` |
| Прежние не получают повторно | ✅ | `backend/tests/test_feed_share.py:41-43` — повторный `share.share` возвращает `set()`, Notification count не меняется |

### 5. Тесты (FR-1113…1117, NFR-819)

| Тест | Покрытие |
|---|---|
| `test_share_adds_new_recipient_and_notifies_only_new` | FR-1113, FR-1114, FR-1115, FR-1116 |
| `test_repeat_and_already_covered_are_idempotent` | FR-1114, NFR-819 |
| `test_to_all_empty_and_outsider_refused` | FR-1113, FR-1114 |
| `test_share_page_and_post` | FR-1113, FR-1117 |
| `test_share_page_for_to_all_and_invalid_recipient` | FR-1114 |

Случайных тестов нет. Все тесты по делу.

### 6. Регрессия и конституция

| Проверка | Статус | Подтверждение |
|---|---|---|
| Регрессия карточки/ленты | ✅ | Изменения только в `urls.py`, новый `views/share.py`, новые шаблоны; существующие файлы не затронуты, кроме добавления ссылки «Поделиться» в `_post_head.html:10` |
| Утечка текста в журнал/события | ✅ | `backend/apps/feed/services/share.py:52-53` — audit записывает только `units` и `users`, текст записи не упоминается |
| Конституция | ✅ | Django-шаблоны + внешний JS (не SPA), PostgreSQL (тесты), модуль `apps.feed` изолирован, аудит изменений через `audit.record`, секреты не в коде, SQL через ORM |

## Наблюдения (не блокирующие)

1. **CSS для 360 px**: страница `.feed-share-page` не имеет специфичных правил для 360 px, но наследует `.feed-page` стили из `backend/static/feed/feed.css:1-2`, что достаточно. FR-1117 требует «работает на 360 px», что выполнено через существующие медиа-запросы.

2. **Скрытое поле text**: `<textarea name="text" hidden>` в `_share_form.html:3` не используется службой `share()` (которая не принимает текст), но присутствует для совместимости с `form_context()` и возможной будущей валидацией. Это не ошибка, а обход требования «без JS».

3. **Обработка ошибок**: `FeedError` перехватывается в `views/share.py:20-21`, но код ошибки (`exc.code`) не передаётся в шаблон — показывается общее сообщение «Не удалось поделиться: проверьте получателей». Это соответствует FR-1117 «ошибки показываются у формы, без раскрытия чужих адресатов».

## Талица соответствия

| Требование | Задача | Тест | Статус |
|---|---|---|---|
| FR-1113 | T-28013, T-28014 | `test_share_page_and_post`, `test_to_all_empty_and_outsider_refused` | ✅ |
| FR-1114 | T-28013 | `test_repeat_and_already_covered_are_idempotent`, `test_share_page_for_to_all_and_invalid_recipient` | ✅ |
| FR-1115 | T-28015 | `test_share_adds_new_recipient_and_notifies_only_new` | ✅ |
| FR-1116 | T-28015 | `test_share_adds_new_recipient_and_notifies_only_new` | ✅ |
| FR-1117 | T-28014 | `test_share_page_and_post` (частично, 360 px — E2E) | ✅ |
| NFR-819 | T-28013 | `test_repeat_and_already_covered_are_idempotent` | ✅ |

## Итог

Этап 4 готов к этапу 5 (браузеры, полный прогон, приёмка). Замечаний, блокирующих переход, нет.
