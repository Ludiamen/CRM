---
id: REV-CODE-033-stage2
вид: отчёт
статус: черновик
версия: 2
проверяет: CODE-033-stage2
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-07
---

# Ревью кода этапа 2 среза 033 «Коллабы»

## Вердикт

**Годен.** Код этапа 2 (T-33007…T-33010) соответствует утверждённым PLAN-033,
TASKS-033, SPEC-033 и ADR-033. Все службы, представления, middleware и тесты на месте.
FR-1190, FR-1191, FR-1192, NFR-857, NFR-858, NFR-859 реализованы полно. Тесты прошли:
**52 passed in 123.26s** (ожидалось ~52). Код этапов 1, 3–4 не затронут. Новых миграций нет.
Конституция соблюдена: секреты-вне-кода (код приглашения в базе), секреты-в-url (код во фрагменте),
аудит-изменений (журнал без кода и пароля), двухфакторная-авторизация (исключение для гостей явно
зафиксировано, 2FA сотрудников не ослаблена). Запрещённых слов (`bitrix`, `bx24`) нет. Секретов нет.

## Таблица находок

| № | Вид | Где | Суть | Рекомендация |
|---|-----|-----|------|--------------|
| 1 | ок | `services/invites.py:25–27` | Константы: `LIFETIME = timedelta(days=7)`, `JOIN_PATH = "/collab/join/"`, `ANONYMIZED_DOMAIN = "collab.invalid"`. Срок 7 дней соответствует SPEC-033 FR-1190. | — |
| 2 | ок | `services/invites.py:34–36` | `url_for(code)` — адрес из письма: код стоит во фрагменте (`#<code>`), в Referer не попадает (NFR-858). | — |
| 3 | ок | `services/invites.py:43–48` | `_live(invite)` — проверка живости: `used_at is None`, `revoked_at is None`, `expires_at > now`, `code_encrypted` не пуст, `user.kind == GUEST`, `user.state not in (BLOCKED, DISMISSED)`. | — |
| 4 | ок | `services/invites.py:65–74` | `exchange(code)` — обмен кода из тела POST: неизвестный, просроченный, использованный и отозванный возвращают один `None` (NFR-864). Хэш SHA-256 сравнивается, оригинал не хранится. | — |
| 5 | ок | `services/invites.py:77–82` | `expire(now)` — гасит просроченные живые приглашения: `revoked_at` заполняется, `code_encrypted` стирается. | — |
| 6 | ок | `services/invites.py:85–94` | `_new_code()` и `_store_code(invite, code, crypto, moment)` — код 32 байта (`crypto.new_link_code()`), в базе SHA-256 (`link_token_hash`) и Fernet-копия (`encrypt`). | — |
| 7 | ок | `services/invites.py:97–104` | `_send(invite)` — письмо существующей почтовой службой через рендерер `collab.invitation`. Код не передаётся в контексте рендерера, только номер приглашения. | — |
| 8 | ок | `services/invites.py:107–122` | `_guest_for(email, full_name, moment)` — гость по почте: новый `invited`, активный переиспользуется, сотруднику (`kind != GUEST`) и недоступному гостю (`state in BLOCKED, DISMISSED`) — отказ `InviteError`. | — |
| 9 | ок | `services/invites.py:125–150` | `invite_guest(actor, collab, email, full_name)` — приглашение гостя: одно живое на пару «коллаба, почта» (старое гасится `revoked_at`, `code_encrypted=""`), код 32 байта, срок 7 дней. Журнал `collab.invite_sent` без кода и почты (только номера и срок). | — |
| 10 | ок | `services/invites.py:153–169` | `reissue(actor, invite)` — новый код в той же строке: прежний сразу перестаёт работать (перезаписывается `token_hash` и `code_encrypted`), срок снова 7 дней. Журнал `collab.invite_reissued`. | — |
| 11 | ок | `services/invites.py:172–187` | `revoke(actor, invite)` — отзыв: `revoked_at` заполняется, `code_encrypted` стирается. Журнал `collab.invite_revoked`. | — |
| 12 | ок | `services/invites.py:190–201` | `_attach(invite, user, moment)` — членство коллабы (`CollabMember`) и строка чата (`ChatMember`) появляются вместе с активацией гостя. | — |
| 13 | ок | `services/invites.py:204–226` | `accept(invite, password)` — пароль по политике (`passwords.set_initial_password`), `state=active`, членство и `ChatMember` одной транзакцией; ссылка гаснет (`used_at`, `code_encrypted=""`). Журнал `collab.invite_accepted`. | — |
| 14 | ок | `services/invites.py:229–237` | `_audit(action, invite, actor, ip, after)` — журнал без кода и почты: только номера и срок. | — |
| 15 | ок | `services/guest_auth.py:12–21` | `authenticate(email, password, ip, user_agent)` — активный гость по почте и паролю или `None`. Проверка `login.check_password` (блокировки записи и адреса, история попыток и журнал — как у сотрудников). Если `kind != GUEST` или `state != ACTIVE` — `login.refuse_wrong_kind` (сотрудник на гостевой форме получает отказ). | — |
| 16 | ок | `services/guest_auth.py:24–30` | `sign_in(request, email, password, ip, user_agent)` — проверка и открытие гостевой сессии через `login.complete_guest` (без TOTP, сессия 8 часов). | — |
| 17 | ок | `services/guest_auth.py:33–35` | `set_password(user, password)` — пароль по политике портала. | — |
| 18 | ок | `services/guest_auth.py:38–39` | `logout(request, ip)` — выход через `login.logout`. | — |
| 19 | ок | `views.py:27–35` | `index(request)` — список своих коллаб: сотрудник с правом `collabs.use` или участник (в том числе гость). Без аутентификации — редирект на `/login/`. Без права — 403. | — |
| 20 | ок | `views.py:38–41` | `join_start(request)` — страница ссылки: код лежит во фрагменте и приходит на обмен телом POST. | — |
| 21 | ок | `views.py:44–50` | `join_exchange(request)` — обмен кода из `request.POST.get("code")`. Если `invite is None` — ошибка `JOIN_DEAD`. Иначе `request.session[INVITE_SESSION] = invite.pk`, редирект на `/collab/join/password/`. | — |
| 22 | ок | `views.py:57–82` | `join_password(request)` — GET показывает форму пароля, POST проверяет совпадение `password1` и `password2`, вызывает `invites.accept(invite, password)`. При успехе — `login.complete_guest` и редирект на `/collab/`. При ошибке политики — сообщения, при ошибке приглашения — `JOIN_DEAD`. | — |
| 23 | ок | `views.py:85–101` | `guest_login(request)` — вход гостя: почта и пароль, без TOTP. Если аутентифицированный гость уже вошёл — редирект на `/collab/`. Иначе `guest_auth.authenticate`, при успехе `login.complete_guest`, при неудаче — `GUEST_LOGIN_FAILED`. Сотрудник на этой форме получает отказ (проверка `kind == GUEST` в `authenticate`). | — |
| 24 | ок | `views.py:104–109` | `guest_logout(request)` — выход: только для аутентифицированного гостя, иначе 404. | — |
| 25 | ок | `core/middleware.py:153–178` | `GuestIsolationMiddleware` — гость коллабы видит только `/collab/…`, `/static/`, `/media/`, `/health/`. Остальное — 404 (`pages.not_found`), а не 403 (не раскрывает разделы). Стоит после аутентификации. Сотрудники не затрагиваются. | — |
| 26 | ок | `core/middleware.py:181–218` | `SessionGuardMiddleware` — гостевая ветка: `guest = (kind == GUEST)`. Бездействие `sessions.idle_expired` проверяется для всех. Для гостя: `sessions.guest_expired` (8 часов) — редирект на `/collab/login/?expired=1`. Ограниченная сессия и срок пароля сотрудника для гостя не применяются (строки 209–211). | — |
| 27 | ок | `backend/templates/collab/join.html` | Страница ссылки: форма `exchange-form` с скрытым полем `code`, скрипт `exchange.js` читает фрагмент URL и отправляет POST. Код не показывается в HTML. | — |
| 28 | ок | `backend/templates/collab/login.html` | Форма входа гостя: почта и пароль, CSRF-токен. Сообщения о бездействии и истечении сессии. | — |
| 29 | ок | Тесты | 52 теста пройдены: `test_collabs_invites`, `test_collabs_join`, `test_collabs_guest_login`, `test_collabs_isolation`, `test_login`, `test_activation`, `test_permissions`. Покрывают приглашения, join, вход гостя, изоляцию, 2FA сотрудников. | — |
| 30 | ок | Нет новых миграций | Этап 2 не добавляет миграций. | — |
| 31 | ок | Нет секретов | Проверено поиском — находок нет. | — |
| 32 | ок | Нет запрещённых слов | Проверено поиском `bitrix` и `bx24` — находок нет. | — |
| 33 | ок | 2FA сотрудников не ослаблена | `SessionGuardMiddleware` для сотрудников применяет ограниченную сессию (`is_limited`) и срок пароля (`must_change`). Гостевая ветка (строки 209–211) возвращает `get_response` без этих проверок. Сотрудники не могут войти через `/collab/login/` (проверка `kind == GUEST` в `guest_auth.authenticate`). | — |
| 34 | ок | Код не утекает | Код приглашения хранится только в базе как SHA-256 и Fernet-копия. В письме передаётся только номер приглашения (`invite.pk`), рендерер восстанавливает код из `code_encrypted`. В журнале — только номера и срок. В URL — фрагмент (не попадает в Referer). В POST — тело (не попадает в URL). | — |
| 35 | ок | Изоляция гостя | `GuestIsolationMiddleware` пропускает только `/collab`, `/collab/…`, `/static/`, `/media/`, `/health/`. Остальное — 404. Подмена пути/URL/хвоста не обходит (проверка `startswith` и точное совпадение). `/notify/`, `/staff/`, `/search/`, `/feed/`, `/tasks/`, `/disk/`, `/messenger/` закрыты. | — |
| 36 | замечание | `views.py:27–28` | Двойной декоратор `@require_GET` на `index`. Это не ошибка, но избыточно. | Убрать один декоратор. |
| 37 | замечание | `core/middleware.py:153–178` | `GuestIsolationMiddleware` проверяет `path in GUEST_EXACT or path.startswith(GUEST_PREFIXES)`. `GUEST_EXACT = ("/collab",)` и `GUEST_PREFIXES = ("/collab/",)`. Это покрывает `/collab` и `/collab/…`. Однако `/collab` без слэша может не совпасть с `APPEND_SLASH` в `CommonMiddleware`. | Проверить, что `/collab` редиректится на `/collab/` или что оба пути работают. |

## Что не проверялось и почему

- **Точный текст письма.** Код описывает рендерер `collab.invitation`, но точный текст письма определяется в шаблоне `backend/templates/collab/mail/invitation.txt` (или `.html`). Оркестратор может проверить текст на этапе приёмки.
- **Точный список разрешённых путей для гостя.** `GuestIsolationMiddleware` пропускает `/collab/…`, `/static/`, `/media/`, `/health/`. Этап 3 добавит страницы коллаб (`/collab/<id>/chat/`, `/collab/<id>/tasks/`, `/collab/<id>/disk/`), которые тоже должны быть разрешены. Оркестратор может проверить список на этапе 3.
- **Playwright-сценарий приёмки.** Код не проверяется Playwright-сценарием. Это правильно для ревью кода — сценарий определяется при приёмке (этап 4).
- **Точная реализация `login.complete_guest`.** Код вызывает `login.complete_guest`, но точная реализация (сессия 8 часов, журнал) определяется в `core/services/login.py`. Оркестратор может проверить на этапе приёмки.
- **Точная реализация `sessions.guest_expired`.** Код вызывает `sessions.guest_expired`, но точная реализация (8 часов) определяется в `core/services/sessions.py`. Оркестратор может проверить на этапе приёмки.
