---
id: REV-PLAN-049
вид: отчёт
статус: черновик
версия: 1
проверяет: PLAN-049 sha256:9a8b494fd4aa7cb3b91c8f162f9cc3af6cc2e23b7fbbe877fec9f8104631e98c
исполнитель: alibaba-token-plan/qwen3.8-max
дата: 2026-12-29
---

# Ревью PLAN-049 «Второй фактор по выбору — TOTP или код на почту» (срез 049)

Проверяющий — `alibaba-token-plan/qwen3.8-max` (семейство Qwen); автор черновиков —
DeepSeek V4.1 Flash (семейство DeepSeek) — ревью независимо по правилу владельца 2026-11-28.
Основания: HEAD `cc95064e` ветки `slice/049-email-otp`, SPEC-049 (отчёт
`docs/reviews/SPEC-049.md`), ADR-0042, constitution.json, код backend/. Отпечаток переснят —
`sha256:9a8b494f…`, равен `основан_на` TASKS-049; `основан_на: SPEC-049 sha256:d6f83178…`
равен текущему отпечатку спеки — цепочка SPEC→PLAN→TASKS замкнута. Все ссылки на код
сверены построчно; документы и код ревьюер не менял.

## Вердикт

**Годен к подписи. Блокеров нет.** Контракты реализуемы на HEAD без новых пакетов
(`rq`, `django-otp`, `qrcode`, `redis` уже в requirements.txt:7–25); все названные файлы,
функции, маршруты, шаблоны и точные числа подтверждены; миграция `core 0029` свободна;
таблица «Сверка с конституцией» закрывает затронутые инварианты без нарушений; диапазоны
FR-1327…1335 и NFR-916…919 покрыты тестами и этапами. Три фактические неточности формулировок
(№ 1–3 ниже) на реализуемость не влияют.

## Таблица находок

| № | Вид | Где | Суть | Рекомендация |
|---|-----|-----|------|--------------|
| 1 | примечание | «Вход и представления», шаблоны (plan.md:185–190) | `templates/auth/login_code.html` и `templates/me/_security.html` перечислены в списке «новые», но оба уже существуют (backend/templates/auth/login_code.html — его рендерит `auth.login_code`, urls.py:14; backend/templates/me/_security.html). Намерение верно и из того же абзаца очевидно («login_code.html (ветка email)», «_security.html показывает активный способ») — это доработка, а не создание; новых — `me/email_code.html`, `activation/email_code.html`, `_email_code_body.html` (прецедент корневых `_totp_body.html`, `_codes_body.html` есть). | При правке разделить «новые» и «дорабатываемые»; на подпись не влияет. |
| 2 | примечание | «Вход и представления» (plan.md:137–138) | «`LoginAttempt.BAD_CODE`» — константа `BAD_CODE` принадлежит `LoginResult` (models/audit.py:21–27: SUCCESS, BAD_PASSWORD, BAD_CODE, LOCKED, IP_LOCKED, BACKUP_CODE); `LoginAttempt` — модель истории (audit.py:30). Смысл («пишем попытку с BAD_CODE как сейчас», login.py:146–149) понятен. | Заменить на `LoginResult.BAD_CODE`. |
| 3 | примечание | «Настройки, почта и сопровождение» (plan.md:194–199) | `BOOL_FIELDS` в `services/security_settings.py` сегодня нет: `FIELDS` (:16–20) — одиннадцать целочисленных полей с `BOUNDS` (:32–45), `validate`/`update` идут по `FIELDS`. Плановая фраза «в FIELDS/BOOL_FIELDS — as_dict, validate, update с булевым полем» читается как ссылка на существующую структуру. Также тест `set(BOUNDS) == set(support.SECURITY_FIELDS)` (test_security_settings_bounds.py:46, support.py:37) потребует согласования: булево поле входит в `FIELDS`/`SECURITY_FIELDS`, но не в `BOUNDS`. План уже заявляет «тесты границ и настроек обновляются» — покрытие есть. | Явно назвать `BOOL_FIELDS` новой структурой и упомянуть `backend/tests/support.py` в списке обновляемых файлов. |
| 4 | ок | Технический контекст против HEAD | Все ссылки подтверждены: login.py — `PasswordStep` (:29–34, поля `ok/user/limited/reason`, `factor` отсутствует — добавление корректно), `CodeStep.via` (:38–41, «totp»/«backup»), `check_password` (:102), `check_code` (:129), `complete` (:153, ветвление `LoginResult.BACKUP_CODE`/`SUCCESS`), `_count_failure` (:79), `register_other_failure` (:93), `login.failed`/`login.success` (:71,148,168); middleware.py — `LIMITED_ALLOWED` (:17), редирект ограниченной сессии (:214); models/security.py — `OneTimeLink` (:19), `EncryptedTOTPDevice` (:38), `BackupCodeDevice` (:75), `BackupCode` (:99, «hex от HMAC-SHA256(BACKUP_CODE_PEPPER, код)»); services: totp.py — `confirm_enrollment` (:62), `has_confirmed` (:26); second_factor.py — `has_second_factor` = `totp.has_confirmed` (расширение до `method()` аддитивно); backup_codes.py; permissions.py — `has_any_permission` (:132); accounts.py — `update_profile` (:175), `rehire` (:276), `reset_second_factor` (:334), `complete_activation` (:355); passwords.py — `change_password` (:70), `reset_password` (:92); settings.py — `SecuritySettings` (:7); security_settings.py — `get()` (:55), аудит `security_settings.updated` (:106); views: factor.py — `totp_step(request, user, *, template, done_url, context)` (:24, `email_step` по образцу), `codes_step` (:42); me.py — `RESULT_TITLES` (:27), `_security_context` (:67, уже даёт `has_totp`), `totp_page` (:186); activation.py — `STEPS = ("profile", "password", "totp", "codes")` (:22), `_first_open` (:36); urls.py — `login/code/` (:14), `me/security/totp/` (:38), `activate/<str:step>/` (:22); crypto.py — HMAC с `BACKUP_CODE_PEPPER` (:61), `encrypt` (:25); rotate_field_keys.py (:28); retention.py — `purge_expired_links` (:25); mail/services.py — `SUBJECTS` (:30, 6 шаблонов), `SECRET_CONTEXT` с `code` (:41), `enqueue` (:66), `send(template, to, context, *, related_user=None)` (:83, параметр `retries` — плановое добавление), `Retry(max=11, interval=[60, 300, 900, 3600] + [10800] * 7)` (:10,77); mail/tasks.py — `LinkGone` (:40) → `final=FAILED` без повторов (:137–139, образец `CodeGone`), `build_context` (:66, `links.current_link(message.related_user, …)` :78), `deliver_message` (:116); `related_user` у `MailMessage` есть (models.py:30). | — |
| 5 | ок | Модель данных и миграция | Последняя миграция core — `0028_feedback_permission`; `core 0029_email_otp` свободна. `EmailFactorDevice(django_otp.models.Device)` — образец `EncryptedTOTPDevice(Device)` с `Meta(Device.Meta)`/`default_permissions = ()` (security.py:38–53). Поля `EmailOTPCode` (HMAC-SHA256 64 hex, Fernet-копия, `session_hash`, сроки) соответствуют образцам `BackupCode` (hex HMAC) и `OneTimeLink.code_encrypted`; кода `email_otp`/`EmailOTPCode`/`EmailFactorDevice` в HEAD нет — коллизий нет. `AlterField LoginResult` (новые choices `EMAIL_CODE`) в той же или следующей миграции заявлен. Валки-ключи `emailotp:*` — новый префикс, пересечений с `lockout`/`valkey` нет. | — |
| 6 | ок | Почта, ротация, очистка, числа | `SUBJECTS` в HEAD — 6 шаблонов (`invitation`, `password_reset`, `account_locked`, `new_device`, `second_factor_reset`, `password_changed`); плановые `login_code` и `second_factor_changed` дают 6 → 8; точные списки в тестах названы верно: test_mail.py:63 (`set(letters) == {...6...}`) и test_mail_pipeline.py:18 (`TEMPLATES = {...6...}`). `LOGIN_RETRIES = Retry(max=2, interval=[10, 20])` — «короткие повторы» вместо долгих 11 (services.py:10) — соответствует решению владельца «RQ без долгих повторов»; `SECRET_CONTEXT` уже отфильтрует `code` из `job.meta` (services.py:41,57). `rotate_field_keys` расширяется перебором (commands/rotate_field_keys.py:28). `purge_expired` подключается в `purge_expired_links` — cron не растёт (register-счётчик не затрагивается). Заявлено корректно: права, cron, меню, уведомления, `POINTS`, `StoredFile` не меняются — новых прав/видов уведомлений/пунктов меню в контрактах нет. Тексты «приложение-генератор» в `second_factor_reset.txt` и flash `staff_reset_2fa` (views/staff_actions.py:169–180) обобщаются — план это покрывает. | — |
| 7 | ок | Конституция, безопасность, этапы | Таблица сверки — 10 инвариантов, все существуют в constitution.json (кроме имени «секреты-в-коде» — см. № 9), нарушений нет: фактор и коды в `apps.core`, почта в `apps.integrations.mail` (модуль-приложение); второй фактор обязателен (двухфакторная-авторизация); коды только телом POST (секреты-в-url); HMAC+Fernet, `***` в отчётах (секреты-вне-кода); ORM (sql-только-параметры); тест на каждый FR/NFR (тест-на-требование); без новых пакетов (стек). Привязка кода к сессии (`session_hash`) и `select_for_update` в `verify` закрывают гонку и чужую сессию (NFR-916); `mask_email` — минимум раскрытия. Этапы 1–4 соответствуют TASKS-049; приёмка — `specs/049-email-otp/acceptance.md`, независимые ревью CODE-049-stage1/2 и ACCEPT-049 «модель другого семейства», полный прогон через `systemd-run --user` — по правилам CLAUDE.md. | — |
| 8 | примечание | Маршруты (plan.md:168–171) | Новый `/activate/email/` конфликтует с общим `activate/<str:step>/` (urls.py:22): «email» не входит в `STEPS` (:22) и общий шаг-вью вернул бы 404. В Django побеждает первый совпавший путь — явный маршрут нужно зарегистрировать выше общего. План этого не оговаривает; риск устраняется на GREEN одной строкой. | Упомянуть порядок регистрации в контракте маршрутов (или проверить на T-49005/49006). |
| 9 | примечание | Таблица сверки (plan.md:21) | Строка «секреты-в-коде» — код инварианта в constitution.json «секреты-вне-кода» (SPEC-049 использует верное имя; в утверждённой SPEC-047 встречается то же написание «секреты-в-коде» — прецедент). Строки «права и минимум доступа» как кода инварианта в constitution.json нет (смысл верный). На ворота не влияет. | Унифицировать имена с конституцией при правке. |

## Остаток (не блокеры)

- № 1 — «новые» vs существующие `login_code.html`, `_security.html`.
- № 2 — `LoginAttempt.BAD_CODE` → `LoginResult.BAD_CODE`.
- № 3 — `BOOL_FIELDS` — новая структура; упомянуть `tests/support.py`.
- № 8 — порядок регистрации `/activate/email/` относительно `activate/<str:step>/`.
- № 9 — имена инвариантов в таблице сверки.

## Что не проверялось и почему

- Запуск тестов, поведение RQ/Valkey/SMTP в рантайме, браузерный проход — этапы 1–3 плана;
  ревью статическое.
- Реализуемость `select_for_update` в `verify` при SQLite-тестах — в проекте PostgreSQL
  (инвариант «бд»), образец блокировок есть в lockout/backup_codes; прогон — T-49001/49011.
- Корректность будущих шаблонов `mail/login_code.txt`, `mail/second_factor_changed.txt` —
  файлы ещё не созданы; стиль тем сверен с `SUBJECTS` («…в портале «{name}»»).

Ворота: `python3 tools/sdd.py проверить` на HEAD `cc95064e` — **ошибок 0**; 4 прежних
предупреждения (CODE-025-stage1, SPEC/PLAN/TASKS-029 в acceptance 029, CAP-57) — не про 049.
