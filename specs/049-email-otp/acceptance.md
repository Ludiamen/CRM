---
id: ACCEPT-049
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-049, PLAN-049, TASKS-049
---

# Приёмка среза 049: второй фактор по выбору — TOTP или код на почту

Срез реализован по утверждённым ADR-0042, SPEC-049, PLAN-049 и TASKS-049
(подписаны владельцем 2026-12-29) в ветке `slice/049-email-otp`.

## Что сделано

- **Модели и миграция `core 0029`:** `EmailFactorDevice`, `EmailOTPCode`
  (HMAC + Fernet, `session_hash`, TTL, сроки), `SecuritySettings.email_otp_enabled`
  (по умолчанию включён), `LoginResult.EMAIL_CODE`.
- **Сервис `apps.core.services.email_otp`:** выпуск 6-значного кода на 10 минут,
  один активный код, привязка к сессии, лимиты Valkey 60 с / 5 в час на запись /
  10 в час на IP через атомарный Lua-счётчик, `select_for_update` и
  `hmac.compare_digest`, гашение и очистка, `rotate_field_keys` и
  `retention.purge_expired_links`.
- **Почта:** шаблоны `login_code` и `second_factor_changed`, короткие повторы
  RQ (2 попытки через 10 и 20 с), `CodeGone` без повторов, код не попадает в
  `job.meta`, тему, журнал и аудит; `second_factor_reset` обобщён.
- **Вход и выбор фактора:** `second_factor.method/confirm_totp/confirm_email`;
  вход по паролю + код из письма с повтором и резервным кодом; выбор и
  переключение TOTP/email в мастере активации и «Безопасности»; ограниченная
  сессия пускает на `/me/security/email-code/`; гости не затрагиваются.
- **Права и настройки:** глобальный переключатель `/settings/security/`;
  email-фактор запрещён держателям `accounts.reset_2fa`, `accounts.manage`,
  `roles.manage`, `settings.security`, при получении права следующий вход
  ведёт на TOTP; сброс фактора, смена почты, увольнение и повторный приём
  удаляют email-фактор и коды; смена/восстановление пароля гасит активные коды.
- **Аудит и история:** события `email_otp.enrolled`, `email_otp.code_issued`,
  `email_otp.code_used`, `second_factor.changed`, `login.success` с
  `via=email`, `LoginResult.EMAIL_CODE`; значения кодов не логируются.

## Требования

| Требование | Где закрыто |
|---|---|
| FR-1327 | `test_email_otp.py` (выпуск, TTL 10 минут, 6 цифр, один активный код, привязка к сессии, одноразовость) |
| FR-1328 | `test_email_otp.py` (выбор и переключение фактора в мастере и «Безопасности», один активный фактор) |
| FR-1329 | `test_email_otp.py` (вход по коду, неверный/просроченный/чужой код, резервный код, `EMAIL_CODE`) |
| FR-1330 | `test_email_otp.py` (60 с, 5/час на запись, 10/час на IP, повтор с гашением прежнего кода) |
| FR-1331 | `test_email_otp.py` (HMAC/Fernet, отсутствие кода в `job.meta`/теме/БД, `CodeGone`, `rotate_field_keys`, очистка) |
| FR-1332 | `test_email_otp.py` (переключатель, запрет четырёх прав, блокировка при получении права, гости) |
| FR-1333 | `test_email_otp.py` (уведомление о смене, сброс, смена почты, увольнение, смена пароля) |
| FR-1334 | `test_email_otp.py` (история и аудит), `test_shell.py`, `test_pages_stage3b.py`; браузерный smoke на стенде — 10/10 (`crm-work/slice049/browser/results.json`), включая 360 px |
| FR-1335 | `test_email_otp.py`, `test_totp.py`, `test_activation.py`, `test_login.py`, `test_mail.py`, `test_mail_pipeline.py` |
| NFR-916 | `test_email_otp.py` (секреты, HMAC, `select_for_update`; гонка отдельным потоковым тестом не запускалась) |
| NFR-917 | `test_capacity.py` (число запросов истории входов не растёт); отдельный замер 1 секунды не выполнялся |
| NFR-918 | `test_email_otp.py` (письмо с кодом, отсутствие кода в журнале/теме, `CodeGone`) |
| NFR-919 | целевые и регрессионные прогоны, полный прогон и браузерный проход через Mailpit (15/15) — ниже |

## Проверки

- **Новые и затронутые тесты:** `test_email_otp.py` (21 функция, включая
  параметризацию прав), `test_mail.py`, `test_mail_pipeline.py` —
  **74 passed** в контрольном прогоне вместе с `test_audit.py`,
  `test_announcements.py`, `test_capacity.py` на HEAD после замечаний ревью.
- **Полный серверный прогон (T-49011):** `crm-work/slice049/full.log` —
  **6715 passed, 5 deselected, 3 warnings** за 54:35, `full.exit=0` на HEAD
  `e9ab85b0`; после него учтены только неблокирующие замечания ревью и
  повторены затронутые наборы (74 passed).
- **Миграции:** `makemigrations --check --dry-run` — `No changes detected`.
- **Ворота:** `python3 tools/sdd.py проверить` — 0 ошибок, 4 прежних
  предупреждения вне среза 049; `tools` — 176 OK (1 skipped).
- **Ревью кода:** `docs/reviews/CODE-049-stage1.md`, `CODE-049-stage2.md` —
  независимый ревьюер `alibaba-token-plan/qwen3.8-max`, **годен, блокеров
  нет**; неблокирующие замечания учтены (уникальные ключи аудита, подсказка
  сброса, атомарные лимиты Valkey, обратная совместимость `verify_code`,
  дополнительные тесты).

## Слияние и стенд

- Ветки `slice/048-mail-senders` и `slice/049-email-otp` слиты в `main`
  (коммиты слияния `e9dbca70`, `e9dee65c`); `origin/main` обновлён.
- Стенд в ВМ переключён на `main`, образы `web` и `nginx` пересобраны, миграция
  `core 0029` применена (`Applying core.0029_email_otp... OK`), службы
  пересозданы; `/health/` — `ok`, `SecuritySettings.email_otp_enabled = True`,
  новый `email_otp.py` в образе; `crm-work/slice049/stand-check.log`.
- Живая отправка кода на боевой SMTP стенда не выполнялась (чтобы не слать
  тестовые письма на корпоративную почту); `worker-mail` пересоздан на новом
  образе.

- **Браузерный проход среза через Mailpit (Яндекс Браузер, 360 px):**
  **15/15 проверок** (`crm-work/slice049/browser/results.json`, скриншоты
  01–06, скрипт `walkthrough_mailpit.py`) — вход на 360 px, ограниченная
  сессия, отправка кода на почту, получение письма с кодом из Mailpit,
  подтверждение кода и переход к резервным кодам, вход в портал, активный
  email-фактор в «Безопасности», вход по коду из письма во втором контексте
  (с проверкой неверного кода), переключение на TOTP. Web и worker-mail
  временно переводились на `SMTP_HOST=mailpit`; после прохода сервисы
  возвращены на боевой SMTP `mail.gazpromvrn.ru`, `/health/` — `ok`, Mailpit
  очищен. Временные пользователи `e2e-049-*` переведены в «уволен». Отказ
  держателю права безопасности проверен модульными тестами.

## Закрытие среза

- T-49009 закрыт браузерным проходом через Mailpit (15/15); T-49010 — стенд
  обновлён и возвращён на боевой SMTP; T-49012 — ревью приёмки
  `docs/reviews/ACCEPT-049.md` (qwen3.8-max, «Годна», блокеров нет) и HANDOFF
  обновлены.
