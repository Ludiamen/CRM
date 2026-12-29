---
id: TASKS-049
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-049
основан_на: PLAN-049 sha256:9a8b494fd4aa7cb3b91c8f162f9cc3af6cc2e23b7fbbe877fec9f8104631e98c
подпись: Максим | 2026-12-29T14:52+03:00 | sha256:9fdf844cf58d038dea94093a5178cdf4d5e08bc1309aef73b74ec11ef4d3238d
---

# Задачи среза 049

## Этап 1 — модель, настройка, сервис и почта

- [x] T-49001 [code] RED: модель `EmailFactorDevice`, `EmailOTPCode` и
  `SecuritySettings.email_otp_enabled`; миграция `core 0029`; тесты
  HMAC/Fernet, TTL 10 минут, 6 цифр, один активный код, лимиты 1/60 с и
  5/час на запись, 10/час на IP, запрет прав безопасности, выключенный
  переключатель, `rotate_field_keys` и очистка —
  `backend/tests/test_email_otp.py`, `backend/tests/test_field_keys.py`,
  `backend/tests/test_security_settings_bounds.py` — (FR-1327, FR-1330,
  FR-1332, NFR-916).
- [x] T-49002 [code] Реализация: `models/security.py`, `models/settings.py`,
  `services/crypto.py`, `services/email_otp.py`,
  `services/second_factor.py`, `rotate_field_keys.py`, `retention.py`,
  `services/security_settings.py`; миграция `core 0029` — (FR-1327,
  FR-1330, FR-1332, NFR-916, NFR-917).
- [x] T-49003 [code] Почтовый шаблон `login_code`, короткие повторы RQ,
  `tasks.build_context` с живым кодом из базы и `CodeGone`, шаблон
  `second_factor_changed`, обобщение `second_factor_reset`; тесты писем
  без кода в `job.meta`/журнале/теме и обновление точных списков шаблонов —
  `backend/apps/integrations/mail/services.py`,
  `backend/apps/integrations/mail/tasks.py`,
  `backend/apps/integrations/mail/templates/mail/`,
  `backend/tests/test_mail.py`, `backend/tests/test_mail_pipeline.py`,
  `backend/tests/test_email_otp.py` — (FR-1327, FR-1331, FR-1333,
  NFR-918).
- [x] T-49004 [review] Независимое ревью этапа 1 (модель, лимиты, секреты,
  почта) — `docs/reviews/CODE-049-stage1.md` — (FR-1327, FR-1330…1333,
  NFR-916…918).

## Этап 2 — вход, мастер, «Безопасность» и сброс

- [x] T-49005 [code] RED: вход по email-коду (выпуск после пароля, страница
  кода, повтор с лимитом, неверный/просроченный/чужой код, резервный код),
  выбор и переключение фактора в мастере и «Безопасности», запрет прав
  безопасности при входе, ограниченная сессия пускает на `/me/security/email-code/`,
  аудит/история — `backend/tests/test_email_otp.py`,
  `backend/tests/test_login.py`, `backend/tests/test_activation.py`,
  `backend/tests/test_totp.py`, `backend/tests/test_shell.py`,
  `backend/tests/test_login_failed_audit.py` — (FR-1328, FR-1329, FR-1334,
  FR-1335, NFR-919).
- [x] T-49006 [code] Реализация: `services/login.py`, `services/second_factor.py`,
  `views/auth.py`, `views/factor.py`, `views/me.py`, `views/activation.py`,
  `middleware.py`, `urls.py`, `services/accounts.py`, `services/passwords.py`,
  `models/audit.py`/`services/audit_search.py`, шаблоны `auth/login_code.html`,
  `me/_security.html`, `me/totp.html`, `me/email_code.html`,
  `_email_code_body.html`, `activation/totp.html`,
  `activation/email_code.html` — (FR-1328, FR-1329, FR-1333…1335, NFR-919).
- [x] T-49007 [code] Настройка `/settings/security/`: группа «Второй
  фактор», чекбокс `email_otp_enabled` по умолчанию включён, валидация,
  аудит было/стало, шаблон и тесты — `views/settings.py`,
  `services/security_settings.py`, `templates/settings/security.html`,
  `backend/tests/test_security_settings_bounds.py` — (FR-1332).
- [x] T-49008 [review] Независимое ревью этапа 2 (вход, выбор фактора,
  права, сброс, секреты) — `docs/reviews/CODE-049-stage2.md` — (FR-1328,
  FR-1329, FR-1332…1335, NFR-919).

## Этап 3 — стенд, браузер и полный прогон

- [ ] T-49009 [code] Обновить затронутые тесты и e2e-сценарии, добавить
  браузерный проход: вход по коду из Mailpit, подключение и переключение
  фактора, отказ держателю права безопасности, 360 px; артефакты —
  `crm-work/slice049/browser/` — (FR-1328…1335, NFR-918, NFR-919).
- [ ] T-49010 [arch] Стенд: применить миграцию `core 0029`, проверить
  очередь писем и `worker-mail` на живой отправке кода в Mailpit; артефакты —
  `crm-work/slice049/stand-check.*` — (FR-1327, FR-1331, NFR-917).
- [x] T-49011 [arch] Полный серверный прогон через `systemd-run --user` с
  `crm-work/slice049/full.*`, проверить `makemigrations --check`, ворота
  `sdd.py проверить` и `tools` — (NFR-919).
- [ ] T-49012 [code] Отчёт приёмки `specs/049-email-otp/acceptance.md`,
  независимое ревью `docs/reviews/ACCEPT-049.md`, обновление HANDOFF —
  (все FR/NFR).
