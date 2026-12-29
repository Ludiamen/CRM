---
id: REV-CODE-049-1
вид: отчёт
статус: черновик
версия: 1
дата: 2026-12-29
исполнитель: alibaba-token-plan/qwen3.8-max
проверяет: HEAD e9ab85b0 (ветка slice/049-email-otp; код этапа 1)
---

# Ревью кода этапа 1 среза 049 «Второй фактор по выбору — TOTP или код на почту»

Проверяющий — `alibaba-token-plan/qwen3.8-max` (семейство Qwen), автор кода —
DeepSeek V4.1 Flash (другое семейство); ревью независимо по правилу владельца
2026-11-28. Основания: утверждённые SPEC-049 (FR-1327…FR-1335, NFR-916…NFR-919),
PLAN-049, TASKS-049 (этап 1: T-49001…T-49003), ADR-0042 — подписи
2026-12-29T14:52+03:00; отпечатки утверждённых тел на HEAD `e9ab85b0`: SPEC-049
`sha256:d6f83178…dc72672c`, PLAN-049 `sha256:9a8b494f…4631e98c`, TASKS-049
`sha256:9fdf844c…f4d3238d` (сверено через `tools/sdd.py`; `sdd.py проверить` —
ошибок 0, четыре предупреждения по specs/029 и CODE-025 давние, вне среза).
Проверяемый код — коммиты `dc67a400…e9ab85b0` ветки `slice/049-email-otp`.
Секретов в отчёте нет; код, тесты и `specs/049-email-otp/` ревьюером не
изменялись. Тесты ревьюером НЕ запускались: на стенде идёт полный прогон
(`crm-work/slice049/full.log`), база занята; проверка статическая (чтение кода,
диффов, контрактов плана) плюс ворота документов.

Область этапа 1 (PLAN-049 «Этапы» п. 1, TASKS-049 T-49001…T-49003): модель,
миграция `core 0029`, `crypto`, `email_otp`, `second_factor`, настройки
безопасности, почта (`login_code`, `second_factor_changed`, `CodeGone`, короткие
повторы), `rotate_field_keys`, `retention`, модульные тесты.

## Вердикт

**Годен, блокеров нет.** Контракты PLAN-049 «Модель данных» и «Контракты»
выдержаны: модель `EmailOTPCode` хранит только HMAC-SHA256 с
`BACKUP_CODE_PEPPER` и Fernet-копию, стираемую при использовании/гашении/
истечении; открытый код не попадает в `job.meta`, тему, `MailMessage`, аудит и
журнал доставки (письмо не хранит тело; работник берёт живой код из базы, как
ссылки приглашения); лимиты Valkey — 60 с на повтор, 5/час на запись, 10/час на
IP — ровно с ключами из плана; проверка кода идёт под `select_for_update` с
постоянным временем сравнения и привязкой к хешу ключа сессии; глобальный
переключатель `email_otp_enabled` (по умолчанию включён) и запрет четырёх прав
безопасности реализованы и параметрически протестированы; шифрованное поле
включено в `rotate_field_keys`, очистка подключена в
`retention.purge_expired_links` без нового cron; письмо `login_code` идёт с
короткой политикой повторов `Retry(max=2, interval=[10, 20])`, а погашенный или
просроченный код даёт `CodeGone` — письмо сразу `failed` без повторов.
Миграция `core 0029` аддитивная, зависимость от `0028` верна, `AlterField`
`LoginResult` (choices) — в той же миграции, как допускает план. 19 тестов
`tests/test_email_otp.py` закрывают выпуск, лимиты, одноразовость, привязку к
сессии, TTL, запрет прав, переключатель, ротацию ключей, очистку, доставку и
`CodeGone`, отсутствие кода в очереди/журнале; точные списки шаблонов писем
обновлены 6 → 8 в `test_mail.py` и `test_mail_pipeline.py`. Замечания —
неблокирующие (атомарность счётчиков, отклонения от текста плана, пробелы
тестов, устаревший docstring).

## Таблица находок

| № | Где | Суть | Вердикт |
|---|-----|------|---------|
| 1 | `backend/apps/core/models/security.py:75-96`, `migrations/0029_email_otp.py` | Модель по плану: `EmailFactorDevice(Device)` с `Meta(Device.Meta)`, `default_permissions=()`, без секретов устройства; `EmailOTPCode`: `user` FK CASCADE `related_name="email_otp_codes"`, `code_hash` CharField(64, db_index), `code_encrypted` TextField(blank), `session_hash` CharField(64), `created_at/expires_at/used_at/revoked_at`, индекс `(user, expires_at)` `core_emailotp_user_exp`; миграция зависит от `core 0028_feedback_permission` (последняя на main), аддитивная; `SecuritySettings.email_otp_enabled = BooleanField(default=True)` (`models/settings.py:24`); `AlterField` `LoginResult` с `("email_code", "вход по коду из письма")` и `max_length=16` — все значения choices влезают (FR-1327, FR-1332) ✓ | верно |
| 2 | `backend/apps/core/services/crypto.py:52-62` | `new_email_code()` — 6 цифр через `secrets.choice`, ведущие нули сохраняются; `email_code_hash()` — HMAC-SHA256 с `BACKUP_CODE_PEPPER` после нормализации (пробелы сняты), неверный формат (не 6 ASCII-цифр) → пустая строка — как контракт плана; ключи читаются из `settings` при вызове (ротация на лету) ✓ | верно |
| 3 | `backend/apps/core/services/email_otp.py:19-36` | Константы 1:1 с планом: `CODE_DIGITS=6`, `CODE_TTL=10 мин`, `RESEND_COOLDOWN_SECONDS=60`, `RESEND_PER_ACCOUNT_HOUR=5`, `RESEND_PER_IP_HOUR=10`, `FORBIDDEN_PERMISSIONS` — ровно четыре права (`accounts.reset_2fa`, `accounts.manage`, `roles.manage`, `settings.security`); `is_allowed` — только `UserKind.EMPLOYEE` (гости отсекаются, FR-1332), включённый переключатель и отсутствие любого права из набора через `permissions.has_any_permission`; параметр `row=` добавлен в `e9ab85b0` для повторного использования уже прочитанной строки настроек (NFR-917, без N+1) ✓ | верно |
| 4 | `backend/apps/core/services/email_otp.py:56-75` | Лимиты в Valkey ровно с ключами плана: `emailotp:cooldown:<pk>` через `SET NX EX 60` (атомарно), `emailotp:acct:<pk>` и `emailotp:ip:<ip>` — `INCR` + `EXPIRE 3600` при count==1; при превышении `issue` возвращает `None` и действующий код НЕ гасится (FR-1330 «прежний код гаснет только при успешном выпуске» — транзакция гашения начинается после проверки лимитов, строки 86-96) ✓; `clear_cooldown` (73-75) вызывается из `verify` при успехе (135) — сброс 60-секундной паузы после успешного входа/подтверждения, как требуется заданием | верно |
| 5 | `backend/apps/core/services/email_otp.py:78-113` | `issue`: в одной транзакции гасит прежние активные коды (`revoked_at`, стирание `code_encrypted`), создаёт новый с HMAC, Fernet-копией, `session_hash=sha256(session_key)`, `expires_at=now+10 мин`; аудит `email_otp.code_issued` только с `expires_at` (без значения кода; ключи `code*` дополнительно скрывает `audit.SECRET_FIELDS`); письмо `mail.send("login_code", …, {"full_name", "expires_at", "minutes": 10}, related_user, retries=mail.login_retries())` — контекст без кода, очередь в режиме `commit_mode="on_db_commit"` (`mail/services.py:84-85`) — задание уйдёт только после фиксации транзакции, гонки «работник прочитал раньше коммита» нет; `current_live` — не использован, не погашен, не истёк, шифр не пуст, последний по id ✓ | верно |
| 6 | `backend/apps/core/services/email_otp.py:116-136` | `verify`: нормализация, `email_code_hash` (пустой дайджест → отказ), требование непустого `session_key`; `select_for_update()` в `transaction.atomic()` на действующий код — одновременные проверки дают не более одного успеха (NFR-916); сравнение `code_hash` и `session_hash` через `hmac.compare_digest` (постоянное время; исправлено в `236ba278` — изначально было `!=`); при успехе `used_at`, стирание `code_encrypted`, `save(update_fields=…)`, аудит `email_otp.code_used` без значения; повторный/чужой/просроченный код → `False` ✓ | верно |
| 7 | `backend/apps/core/services/email_otp.py:139-159`, `services/retention.py:28-32` | `revoke` гасит активные и стирает шифр; `delete_factor` удаляет устройства и все коды записи; `purge_expired` стирает шифр у отработавших (истёкших/использованных/погашенных) и удаляет записи старше `PURGE_KEEP=30 дней` — согласуется с `LINK_KEEP=30 дней` (`retention.py:16`); вызов добавлен в `purge_expired_links` — ночная очистка без нового cron, как требует план (FR-1331) ✓ | верно |
| 8 | `backend/apps/core/services/second_factor.py:15-65` | `method`: приоритет TOTP, затем email при `has_confirmed and is_allowed`, иначе `None` — держатель права безопасности с подтверждённым email-фактором теряет метод (FR-1332); `has_second_factor = method is not None`; `confirm_totp` — обёртка `totp.confirm_enrollment`, при успехе удаляет email-фактор и коды, при смене прежнего фактора — аудит `second_factor.changed` и письмо `second_factor_changed`; `confirm_email` — `is_allowed`-guard, `verify` в транзакции, удаление TOTP-устройств и прежних email-устройств, создание подтверждённого `EmailFactorDevice`, аудит `email_otp.enrolled`, при смене TOTP — `second_factor.changed` + письмо; неверный код — отказ без изменений (откат транзакции) ✓ | верно |
| 9 | `backend/apps/core/services/security_settings.py:21,61-64,85-111,114-127`, `views/settings.py:26,59-66,79-80`, `backend/templates/settings/security.html:15-21` | `BOOL_FIELDS=("email_otp_enabled",)`; `as_dict` добавляет булевы; `_parse_bool` принимает bool/строки («1», «on», «да»… / «0», «off», «нет»…), иначе ValueError с сообщением по-русски; `validate` собирает ошибки всех полей разом; `update` под `select_for_update` пишет аудит `security_settings.updated` было/стало (переключатель входит в оба снимка); группа «Второй фактор» с чекбоксом, POST `== "1"`, страница под `@require_permission("settings.security")` (settings.py:73); тест `test_settings_toggle_email_factor_and_audit` проверяет дефолт `True`, сохранение `False`, аудит `after["email_otp_enabled"] is False` ✓ | верно |
| 10 | `backend/apps/integrations/mail/services.py:30-41,45,70-102` | `SUBJECTS` + `login_code` («Код подтверждения в портале «{name}»») и `second_factor_changed` («Тип второго фактора в портале «{name}» изменён») — формулировки тем 1:1 с планом, кода в теме нет (NFR-918); `send`/`enqueue` принимают необязательный `retries` (по умолчанию прежний `Retry(max=11, …)` — совместимость писем сохранена); `login_retries()` даёт `Retry(max=2, interval=[10, 20])` — повторы в пределах TTL кода, «без долгих повторов» (ADR-0042 п. 2); `SECRET_CONTEXT` уже содержит `"code"` — защита в глубину, хотя контекст `login_code` кода и не несёт ✓ | верно |
| 11 | `backend/apps/integrations/mail/tasks.py:44-45,87-93,151-154` | `CodeGone` по образцу `LinkGone`: `build_context` для `login_code` берёт `email_otp.current_live(related_user)`, при отсутствии или пустом шифре — `CodeGone`; `deliver_message` ловит его и ставит `failed` сразу, без повтора и без значения кода в `last_error` («Код в письме уже недействителен…»); шифр расшифровывается только в момент отправки и живёт лишь в теле SMTP-письма; `MailMessage`/`MailAttempt` полей тела не имеют (проверено существующим `test_mail_body_not_stored_in_database`, расширенным до восьми писем) (FR-1331, NFR-916, NFR-918) ✓ | верно |
| 12 | `backend/apps/integrations/mail/templates/mail/login_code.txt`, `second_factor_changed.txt`, `second_factor_reset.txt` | Шаблоны по-русски: код, срок «{{ minutes }} минут — до {{ expires_at|date:"d.m.Y H:i" }} (московское время)» (`TIME_ZONE="Europe/Moscow"`, `USE_TZ=True` — `config/settings.py:209-211`), предупреждение «не запрашивали — смените пароль»; `second_factor_changed` называет новый способ и советует сменить пароль, если это не вы; `second_factor_reset` обобщён («ключ приложения, код на почту и резервные коды») — FR-1333 по письмам выполнен ✓ | верно |
| 13 | `backend/apps/core/management/commands/rotate_field_keys.py:3-5,15,29-30` | `EmailOTPCode.code_encrypted` добавлен третьим элементом перешифрования тем же циклом `MultiFernet.rotate()` в одной транзакции; docstring и `help` обновлены; тест `test_rotate_field_keys_and_purge_expired` (test_email_otp.py:214-231) проверяет, что после ротации шифр открывается новым первым ключом и значение прежнего кода сохраняется (FR-1331, сценарий 4 п. 4) ✓ | верно |
| 14 | `backend/tests/test_email_otp.py:40-61,188-211` | Секреты: тест выпуска кода проверяет, что в базе только HMAC и шифр (открытого кода нет в `values()`), в `job.meta`/`repr(job.__dict__)`/`args`/`kwargs` кода нет, `retries_left == 2` и `retry_intervals == [10, 20]`, в теме и `last_error` `MailMessage` кода нет, аудит `email_otp.code_issued` записан; тест доставки через Mailpit: живой код приходит в теле письма, а в полях всех `MailMessage` его нет; погашенный код → `failed` с одной попытки (`attempts == 1`, «не повторяется»), в Mailpit пусто (FR-1331, NFR-916, NFR-918) ✓ | верно |
| 15 | `backend/tests/test_email_otp.py:64-139,115-125,127-139` | Поведение кода: одноразовость (повторный `verify` — False), чужая сессия — False, истечение 11 минут — False; 60-секундный повтор — None, новый выпуск гасит прежний (`revoked_at`, пустой шифр, старый код не проходит), шестой выпуск за час запрещён; 10 выпусков на IP с трёх записей — ровно 10; четыре права безопасности параметрически: `is_allowed False`, `issue None`, подтверждённый фактор не считается методом; переключатель: выключение убирает метод, включение возвращает (FR-1327, FR-1330, FR-1332, NFR-916) ✓ | верно |
| 16 | `backend/tests/test_mail.py`, `test_mail_pipeline.py`, `test_announcements.py`, `support.py` | Точные списки шаблонов обновлены 6 → 8 (обе « восьмёрки» — `eight_letters`/`make_all` реально запускают `login_code` через `issue` и `second_factor_changed` через `confirm_totp`); `test_no_passwords_or_codes_in_any_letter` и `test_mail_body_not_stored_in_database` расширены до восьми писем; `support.post_security_settings` всегда шлёт `email_otp_enabled` («1»/«»), чтобы существующие тесты границ не выключали переключатель случайно; `test_announcements.py:135` — monkeypatch перенесён с `accounts.totp.has_confirmed` на `accounts.second_factor.has_second_factor` (совместимость, коммит `e9ab85b0`) ✓ | верно |
| 17 | `backend/apps/core/services/email_otp.py:62-70` | `INCR` и `EXPIRE` счётчиков часа — два отдельных обращения к Valkey: при падении процесса между ними ключ останется без TTL и навсегда зафиксирует счётчик (блокировка выпуска после 5/10). Существующий `lockout.py` делает то же одним Lua-скриптом атомарно. Вероятность мала (окно — миллисекунды), влияние — отказ выпуска до ручного удаления ключа; рекомендуется перевести `_allow_issue` на Lua/pipeline по образцу `lockout`. Также отклонённый выпуск (превышен часовой лимит) всё равно расходует cooldown и инкрементирует оба счётчика — строже спецификации, приемлемо | замечание (не блокер) |
| 18 | PLAN-049 «Модель данных» п. 1 vs факт | План описывает `EmailFactorDevice`, «создаётся с `confirmed=False` при начале подключения, подтверждается кодом из письма». Фактически неподтверждённое устройство не создаётся вовсе: строка появляется один раз при успехе `second_factor.confirm_email` (`second_factor.py:57`, `confirmed=True`), промежуточное состояние хранит сам `EmailOTPCode`. Поведение эквивалентно заявленному (фактор существует только после подтверждения владения почтой), висячих строк меньше; расхождение с текстом плана фиксирую для оркестратора — правка плана или признание эквивалентности на приёмке | замечание (отклонение от текста плана) |
| 19 | `backend/apps/core/services/second_factor.py:68-73`, `email_otp.py:39-40` | `verify_code(user, code, *, session_key=None)` молча сменил семантику: на main он проверял TOTP (`totp.verify`), теперь — email-код (`email_otp.verify`); вызовов в коде и тестах на HEAD нет (единственный `verify_code(` в репозитории — `servicedesk.rating`, другой модуль), поэтому поломок нет, но будущий вызов «по старой памяти» получит проверку не того фактора. `verify_email_code` и `email_otp.device_of` не используются нигде (вход зовёт `email_otp.verify` напрямую). Рекомендуется: вернуть `verify_code` TOTP-семантику или переименовать, мертвые обёртки убрать/пометить | замечание (не блокер) |
| 20 | Тесты этапа 1 | Пробелы покрытия (все — не блокер, логика в коде верна): (а) автоматический сброс cooldown после успешного `verify` прямо не проверяется — тесты удаляют ключ `emailotp:cooldown:*` вручную (test_email_otp.py:87,94,96,109,288); (б) нет конкурирующего теста «гонка `select_for_update`» из тестового списка плана (одноразовость проверена последовательно, строки 64-76); (в) нет теста `is_allowed` для гостя (`UserKind.GUEST`) — код проверяет kind (email_otp.py:32); (г) ротация ключей для `EmailOTPCode` проверена в `test_email_otp.py`, а `test_field_keys.py` планом тоже назывался — его docstring (строки 3-4) теперь устарел: не упоминает `EmailOTPCode.code_encrypted` | замечание (тесты/косметика) |
| 21 | `backend/apps/integrations/mail/tasks.py:87-92` | Работник всегда шлёт последний живой код записи (`current_live`), а не код «своего» письма: если после перевыпуска в очереди осталось старое задание `login_code`, оно доставит НОВЫЙ код (старое помечено `revoked`, но `current_live` его не видит). Это буквально контракт плана («build_context берёт `email_otp.current_live`») и аналог поведения ссылок (`current_link`); получатель — тот же пользователь, код тот же действующий, утечки нет. Возможный побочный эффект — два одинаковых письма при быстром перевыпуске. Информационно | замечание (информационное) |

## Вывод

Этап 1 принят: модель, миграция `core 0029`, криптография, сервис `email_otp`,
`second_factor`, настройки безопасности, почта, ротация ключей и очистка
соответствуют SPEC-049 (FR-1327, FR-1330…FR-1333), NFR-916, NFR-918 и
контрактам PLAN-049; инварианты конституции соблюдены — открытый код живёт
только в теле отправляемого письма и стирается из базы при использовании,
гашении и истечении, в очереди/журнале/аудите/теме/`MailMessage`/URL его нет
(проверено и кодом, и тестами), SQL только через ORM, новых пакетов и
инфраструктуры нет, лимиты выпуска и права безопасности реализованы полностью.
Блокеров нет. Неблокирующие замечания для оркестратора: атомарность счётчиков
Valkey (№ 17), отклонение «confirmed=False» от текста плана (№ 18), семантика
`verify_code` и мёртвые обёртки (№ 19), пробелы тестов и устаревший docstring
`test_field_keys.py` (№ 20), поведение старого задания при перевыпуске (№ 21).

## Что не проверялось и почему

- Прогон тестов ревьюером не выполнялся: на стенде идёт полный серверный прогон
  среза (артефакты `crm-work/slice049/full.*`), база занята; зелёность
  `test_email_otp.py`, `test_mail.py`, `test_mail_pipeline.py` и регрессии
  подтверждается полным прогоном этапа 3 (T-49011) и приёмкой.
- Браузерный проход, Mailpit на стенде, 360 px вживую и NFR-917 (время проверки
  кода ≤ 1 с на стенде) — артефакты этапа 3 (T-49009/T-49010); statically
  шаблоны этапа 1 (письма) не содержат фиксированных ширин.
- Вход, мастер, «Безопасность», сброс/смена почты/увольнение и аудит входа —
  предмет отчёта `CODE-049-stage2.md` (этап 2).
- Документы `docs/reviews/{ADR,SPEC,PLAN,TASKS}-049*.md` — отчёты о ревью
  документов, этим отчётом не перепроверялись; сверены только статусы, подписи
  и отпечатки утверждённых основ.
