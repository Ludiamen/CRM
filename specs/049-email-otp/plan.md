---
id: PLAN-049
вид: план
статус: утверждён
версия: 1
зависит_от: CONST, ADR-0042, SPEC-049, TGT-ARCH, TGT-NFR
основан_на: SPEC-049 sha256:d6f83178111f31cd9f5f7f0968f84164300b5d37b746a1739800d5a0dc72672c
подпись: Максим | 2026-12-29T14:52+03:00 | sha256:9a8b494fd4aa7cb3b91c8f162f9cc3af6cc2e23b7fbbe877fec9f8104631e98c
---

# План среза 049: второй фактор по выбору — TOTP или код на почту

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| модуль-приложение | модели и службы фактора в `apps.core`, почтовый шаблон и задание — в `apps.integrations.mail`; точки расширения не ломаются | нет |
| двухфакторная-авторизация | вход по-прежнему требует подтверждённый второй фактор; без него — ограниченная сессия | нет |
| права и минимум доступа | email-фактор запрещён держателям прав безопасности; сброс и смена почты — существующие права | нет |
| аудит-изменений | события выпуска/подключения/смены/сброса/использования кода без значения кода | нет |
| пдн-152фз | в письмах только ФИО и служебные данные; коды не логируются | нет |
| секреты-в-коде | коды/ключи не в коде и отчётах; в базе HMAC и Fernet; в отчётах `***` | нет |
| секреты-в-url | код вводится только телом POST; в адресах только служебные пути | нет |
| sql-только-параметры | только ORM, без сырого SQL | нет |
| тест-на-требование | FR-1327…1335 и NFR-916…919 закрыты тестами и браузерным проходом | нет |
| стек | Django 5.2, PostgreSQL, существующие `django-otp`, `qrcode`, RQ, SMTP; новых пакетов нет | нет |

## Технический контекст

- Вход: `backend/apps/core/services/login.py` (`check_password`, `check_code`,
  `complete`), `backend/apps/core/views/auth.py`, `backend/apps/core/urls.py`,
  `backend/apps/core/middleware.py` (`LIMITED_ALLOWED`).
- Фактор: `backend/apps/core/models/security.py` (`EncryptedTOTPDevice`,
  `BackupCodeDevice`, `BackupCode`, `OneTimeLink`),
  `backend/apps/core/services/totp.py`, `backup_codes.py`, `second_factor.py`,
  `backend/apps/core/views/factor.py`, `me.py`, `activation.py`.
- Настройки и права: `backend/apps/core/models/settings.py`
  (`SecuritySettings`), `services/security_settings.py`, `views/settings.py`,
  `templates/settings/security.html`, `services/permissions.py`
  (`has_any_permission`), `services/accounts.py` (`update_profile`,
  `reset_second_factor`, `rehire`, `complete_activation`).
- Почта: `backend/apps/integrations/mail/services.py` (`SUBJECTS`,
  `SECRET_CONTEXT`, `send`, `enqueue`), `tasks.py` (`build_context`,
  `deliver_message`), шаблоны `mail/*.txt`, тесты `tests/test_mail*.py`.
- Шифрование и очистка: `services/crypto.py`, команда
  `rotate_field_keys.py`, `services/retention.py`, `templates` и тесты
  `tests/test_field_keys.py`, `tests/test_totp.py`, `tests/test_activation.py`,
  `tests/test_login.py`, `e2e` с Mailpit (`tests/e2e/conftest.py`).

## Модель данных

Миграция `core 0029_email_otp` (аддитивная):

1. `EmailFactorDevice(django_otp.models.Device)` — подтверждённый фактор
   «почта»: базовые поля `user`, `name`, `confirmed`; `Meta(Device.Meta)` с
   `default_permissions = ()`. Создаётся с `confirmed=False` при начале
   подключения, подтверждается кодом из письма.
2. `EmailOTPCode`:
   - `user` FK `core.User` (CASCADE, related_name `email_otp_codes`);
   - `code_hash` CharField(64, db_index=True) — HMAC-SHA256 с
     `BACKUP_CODE_PEPPER` (без открытого кода);
   - `code_encrypted` TextField(blank=True) — Fernet-копия только для
     отправки, стирается при использовании/гашении/истечении;
   - `session_hash` CharField(64) — SHA-256 ключа сессии ожидающего вход;
   - `created_at` default `now`, `expires_at`, `used_at` null, `revoked_at`
     null;
   - `Meta.default_permissions = ()`, индекс `(user, expires_at)`.
3. `SecuritySettings.email_otp_enabled = BooleanField(default=True)`.

## Контракты

### `apps.core.services.crypto`

- `new_email_code() -> str` — 6 случайных цифр (`secrets.randbelow`/выбор из
  алфавита цифр, ведущие нули сохраняются).
- `email_code_hash(code: str) -> str` — HMAC-SHA256 с `BACKUP_CODE_PEPPER`
  для нормализованного значения; пустой/неверный формат — пустая строка.

### `apps.core.services.email_otp`

- Константы: `CODE_DIGITS = 6`, `CODE_TTL = timedelta(minutes=10)`,
  `RESEND_COOLDOWN_SECONDS = 60`, `RESEND_PER_ACCOUNT_HOUR = 5`,
  `RESEND_PER_IP_HOUR = 10`, `FORBIDDEN_PERMISSIONS = frozenset({
  "accounts.reset_2fa", "accounts.manage", "roles.manage",
  "settings.security"})`.
- `is_allowed(user) -> bool` — `True` для сотрудника (`UserKind.EMPLOYEE`),
  при включённом `security_settings.get().email_otp_enabled` и отсутствии
  любого права из `FORBIDDEN_PERMISSIONS`
  (`permissions.has_any_permission`).
- `device_of(user)` / `has_confirmed(user)` — подтверждённый email-фактор.
- `issue(user, *, session_key, ip) -> EmailOTPCode | None` — проверяет
  `is_allowed`, лимиты в Valkey (`emailotp:cooldown:<pk>` 60 с,
  `emailotp:acct:<pk>` 3600 с, `emailotp:ip:<ip>` 3600 с); при превышении
  возвращает `None` и не гасит действующий код; иначе в транзакции гасит
  прежние активные коды (стирает `code_encrypted`, ставит `revoked_at`),
  создаёт новый код, сохраняет HMAC/шифр/`session_hash`, ставит
  `mail.send("login_code", user.email, {"full_name", "expires_at",
  "minutes": 10}, related_user=user, retries=LOGIN_RETRIES)`.
- `current_live(user) -> EmailOTPCode | None` — последний действующий код
  для работника письма (не использован, не погашен, `expires_at > now`,
  `code_encrypted != ""`).
- `verify(user, code, *, session_key) -> bool` — формат 6 цифр, сравнение
  HMAC за постоянное время, `select_for_update` по действующему коду,
  проверка `session_hash`, срока; помечает `used_at`, стирает
  `code_encrypted`; возвращает `False` для чужих/просроченных/повторных.
- `revoke(user) -> int` — гасит активные коды и стирает шифр;
  `delete_factor(user) -> None` — удаляет `EmailFactorDevice` и коды;
  `purge_expired(now) -> int` — стирает шифр у истёкших и удаляет старые
  записи (подключается в `retention.purge_expired_links` без нового cron).
- `mask_email(email) -> str` — подсказка вида `a***@domain`.

### `apps.core.services.second_factor`

- `method(user) -> str | None` — `"totp"` при подтверждённом TOTP, иначе
  `"email"` при подтверждённом email-факторе и `email_otp.is_allowed(user)`,
  иначе `None`. TOTP имеет приоритет; `has_second_factor(user)` — `method`
  не `None`.
- `confirm_totp(user, code, *, ip) -> bool` — обёртка над
  `totp.confirm_enrollment`; при успехе удаляет `EmailFactorDevice`, гасит
  email-коды, при смене прежнего email-фактора пишет аудит смены и ставит
  письмо `second_factor_changed`.
- `confirm_email(user, code, *, session_key, ip) -> bool` — проверяет код
  (`email_otp.verify`), в транзакции удаляет подтверждённые TOTP-устройства
  и прежние email-устройства, создаёт/подтверждает `EmailFactorDevice`,
  пишет `email_otp.enrolled`, при смене TOTP ставит письмо
  `second_factor_changed`; неверный код — `login.register_other_failure(
  step="email_code_setup")` на стороне представления.
- `verify_email_code(user, code, *, session_key)` — обёртка для входа.

### Вход и представления

- `login.PasswordStep.factor: str` — выбранный метод; `limited = factor is
  None`. `check_password` заполняет `factor = second_factor.method(user)`.
- `login.check_code(..., factor="totp", session_key=None)`:
  - `backup_code` — как сейчас (`via="backup"`);
  - `factor == "email"` — `email_otp.verify`, `via="email"`;
  - иначе TOTP как сейчас (`via="totp"`).
  Ошибка — существующие `_count_failure`, `LoginAttempt.BAD_CODE`,
  `login.failed`; успех — `CodeStep(ok=True, via=...)`.
- `login.complete`: `via="email"` пишет `LoginResult.EMAIL_CODE` (новая
  запись `LoginResult`; миграция choices) и `login.success` с
  `after={"via": "email"}`; письмо о новом устройстве и кука устройства —
  как сейчас.
- `views/auth.py`:
  - после верного пароля при `factor == "email"` — сохранить `PENDING_*`,
    `request.session.save()`, вызвать `email_otp.issue(...)` с ключом
    сессии; при троттлинге показать страницу кода с сообщением о
    необходимости подождать/повторить, не раскрывая существование записи;
  - `/login/code/` GET/POST: шаблон `login_code.html` различает фактор
    (`factor="email"` — подсказка «код из письма», маскированная почта,
    срок, форма повтора; иначе — прежний TOTP), резервный код доступен в
    обоих случаях;
  - `POST /login/code/resend/` — проверяет `PENDING_*` и что фактор
    сначала email, вызывает `email_otp.issue` с тем же `session_key`,
    показывает сообщение об успехе/лимите, перенаправляет на `/login/code/`;
  - при `via="backup"` и нуле остатка, и при истёкшем пароле — прежнее
    поведение; `_forget_pending` очищает ключи.
- `views/factor.py`:
  - `email_step(request, user, *, template, done_url, context,
    notify_change=True)` — GET показывает подтверждённую почту и кнопку
    «Отправить код» (без автоматической отправки на GET); POST с
    `action=send` вызывает `email_otp.issue` (лимиты), POST с
    `action=confirm` — `second_factor.confirm_email`; ошибка кода —
    `login.register_other_failure`, сообщение, форма остаётся;
  - `totp_step` добавляет в контекст `email_allowed`, `email_url`,
    `active_method`; успешное подтверждение TOTP идёт через
    `second_factor.confirm_totp`; при отсутствии резервных кодов или
    ограниченной сессии — прежний переход к кодам.
- Маршруты `apps/core/urls.py`: `/me/security/email-code/` (`me.email_code_page`),
  `/activate/email/` (`activation.email_step`), `/login/code/resend/`
  (`auth.login_code_resend`). `/me/security/totp/` и `/activate/totp/`
  остаются страницами выбора/TOTP, чтобы сохранить совместимость.
- `middleware.LIMITED_ALLOWED` дополняется `/me/security/email-code/`;
  redirect ограниченной сессии остаётся на `/me/security/totp/`.
- `views/me.py`: `_security_context` — `factor_method`, `has_totp`,
  `has_email`, `email_allowed`, `email_enabled`; шаблон `_security.html`
  показывает активный способ и переключение (кнопка на
  `/me/security/email-code/` только при `email_allowed`, на
  `/me/security/totp/` — всегда).
- `views/activation.py`: `_first_open` проверяет
  `second_factor.has_second_factor(user)`; `STEPS` сохраняет
  `totp`/`codes`, `/activate/email/` разрешён на этапе фактора при живом
  приглашении и текущем открытом шаге `totp`; после подтверждения email —
  переход на `/activate/codes/`; `complete_activation` проверяет
  `second_factor.has_second_factor`.
- `templates/me/totp.html`, `templates/activation/totp.html` — блок выбора
  «Приложение-генератор» / «Код на почту» (ссылка при `email_allowed`);
  новые `templates/me/email_code.html`,
  `templates/activation/email_code.html`,
  `templates/_email_code_body.html`, `templates/auth/login_code.html`
  (ветка email), `templates/me/_security.html`.

### Настройки, почта и сопровождение

- `settings.SecuritySettings.email_otp_enabled`; в
  `security_settings.FIELDS`/`BOOL_FIELDS` — `as_dict`, `validate`, `update`
  с булевым полем; в `views/settings.py` группа «Второй фактор» с
  чекбоксом (по умолчанию включён); шаблон `settings/security.html` рисует
  чекбокс; аудит `security_settings.updated` хранит было/стало; тесты
  границ и настроек обновляются.
- Почта: `SUBJECTS` + `login_code` («Код подтверждения в портале «{name}»»)
  и `second_factor_changed` («Тип второго фактора в портале «{name}»
  изменён»); `send`/`enqueue` принимают необязательный `retries` (по
  умолчанию прежний `Retry(max=11, ...)`); для `login_code` —
  `LOGIN_RETRIES = Retry(max=2, interval=[10, 20])`. `tasks.build_context`
  для `login_code` берёт `email_otp.current_live(message.related_user)`,
  расшифровывает `code_encrypted` в контекст, при отсутствии — новое
  исключение `CodeGone` (как `LinkGone`: письмо сразу `failed`, без
  повторов); `code` не попадает в `job.meta` (`SECRET_CONTEXT`) и
  `MailMessage`. Новые шаблоны `mail/login_code.txt`,
  `mail/second_factor_changed.txt`; тексты `second_factor_reset.txt` и
  подсказок обобщаются («приложение-генератор или код на почту»).
- `rotate_field_keys`: добавить `EmailOTPCode.code_encrypted` в перебор и
  обновить docstring/тесты; `retention.purge_expired_links` дополнительно
  вызывает `email_otp.purge_expired` (cron не растёт).
- `accounts.py`: `reset_second_factor` удаляет `EmailFactorDevice` и
  `EmailOTPCode` (счётчики в аудите `totp.reset`), `rehire` — тоже;
  `update_profile` при изменении почты удаляет подтверждённый email-фактор
  и коды; `complete_activation` — `second_factor.has_second_factor`;
  `passwords.reset_password`/`change_password` гасят активные email-коды
  при смене/сбросе пароля (если не требуют иного по SPEC-001).
- Аудит/история: `LoginResult.EMAIL_CODE`, `me.RESULT_TITLES`,
  `audit_search.py` (категории/подписи `email_otp.*`, `login.success`),
  события `email_otp.enrolled`, `email_otp.code_issued`,
  `email_otp.code_used`, `second_factor.changed`/`email_otp.reset` без
  значения кода; `staff_actions.staff_reset_2fa` сообщение обобщается.
- Совместимость точных чисел: права, cron, меню, уведомления, `POINTS`,
  `StoredFile` не меняются; растёт число шаблонов писем (6 → 8) — обновить
  `tests/test_mail.py`, `tests/test_mail_pipeline.py`; миграция `core 0029`
  и `AlterField` `LoginResult` (choices) в одной миграции или следующей.

## Тесты и приёмка

- Модульные: `tests/test_email_otp.py` — выпуск/лимиты/повтор/гашение,
  HMAC+шифр в базе, нет открытого кода в `job.meta`/журнале, TTL,
  одноразовость и гонка `select_for_update`, привязка к сессии, неверный код
  в общей блокировке, письмо `login_code` и `CodeGone` для просроченного,
  `rotate_field_keys`, очистка, запрет прав, выключенный переключатель,
  сброс/смена почты/увольнение, уведомление о смене.
- Обновить `tests/test_totp.py`, `test_login.py`, `test_activation.py`,
  `test_shell.py`, `test_login_failed_audit.py`, `test_mail.py`,
  `test_mail_pipeline.py`, `test_security_settings_bounds.py`,
  `test_field_keys.py`, `test_org_dismissal.py`, e2e-сценарии сброса/входа
  при необходимости; существующие TOTP-сценарии должны остаться зелёными.
- Браузер: вход по почте через Mailpit, подключение/переключение фактора,
  отказ праву безопасности, 360 px, письма по-русски; артефакты
  `crm-work/slice049/browser/`.
- Полный прогон — через `systemd-run --user` с файлами
  `crm-work/slice049/full.*`; приёмка — `specs/049-email-otp/acceptance.md`,
  независимое ревью этапов и приёмки — `docs/reviews/CODE-049-*.md`,
  `ACCEPT-049.md` (модель другого семейства).

## Этапы

1. Модель, миграция, `crypto`, `email_otp`, настройки, почтовый шаблон,
   `rotate_field_keys`, `retention` + модульные тесты.
2. Вход (`login`, `auth`, шаблон), мастер и «Безопасность», переключение
   фактора, `second_factor`, `middleware`, `accounts`/аудит + тесты.
3. Шаблоны/письма, e2e и браузер на стенде, обновление существующих
   тестов и счётчиков, полный прогон.
4. Отчёт приёмки, ревью, обновление HANDOFF.
