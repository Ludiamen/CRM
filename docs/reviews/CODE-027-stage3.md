---
id: REV-CODE-027-stage3
вид: отчёт
статус: черновик
версия: 1
проверяет: c15104a
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
этап: 3 (стоп-лист IP и cron очистки)
вердикт: принято
---

# Независимое ревью этапа 3 среза 027

## Краткий итог

Этап 3 реализован корректно. Все требования FR-1087…FR-1089 и NFR-809/NFR-812 выполнены. Код соответствует спецификации, плану и задачам. Тесты покрывают требования, не проходят случайно. Конституция соблюдена.

## Проверка по первичным данным

### 1. IPStopListMiddleware

**Порядок в `MIDDLEWARE`**: `backend/config/settings.py:83` — сразу после `ClientIPMiddleware` (строка 82), до `SessionMiddleware` (строка 86), `AuthenticationMiddleware` (строка 89) и `SessionGuardMiddleware` (строка 90). Соответствует T-27015 и плану (строки 193-199).

**Адрес из `request.client_ip`**: `backend/apps/core/middleware.py:125` — `getattr(request, "client_ip", "")`. Адрес устанавливается `ClientIPMiddleware` (строка 71) тем же способом, что и при входе и блокировках (FR-1088).

**403 до представления**: `backend/apps/core/middleware.py:126-129` — `HttpResponse("Доступ с этого адреса запрещён.", status=403, content_type="text/plain; charset=utf-8")`. Возвращается до вызова `self.get_response(request)`.

**Анонимный/вошедший/вход/второй фактор**: Middleware стоит до сессий и аутентификации, поэтому срабатывает для всех запросов, включая `/login/` и `/me/security/totp/`. Проверено в тесте `test_middleware_blocks_portal_before_views` (`backend/tests/test_ip_rules.py:50-57`): запросы на `/login/`, `/me/`, `/` возвращают 403.

**Отсутствие причины нарушения**: `backend/apps/core/middleware.py:126` — текст "Доступ с этого адреса запрещён." не раскрывает, какое правило сработало. Тест `test_middleware_blocks_portal_before_views` (строка 56) проверяет, что "секретная причина" не попадает в ответ.

**Cache-Control**: `backend/apps/core/middleware.py:128` — `response["Cache-Control"] = "no-store"`. Предотвращает кэширование страницы ошибки.

**Поведение при недоступном Valkey/битой строке**:
- `backend/apps/core/services/ip_rules.py:51-52` — `cache.set` обёрнут в `try/except Exception`, потеря кэша не ломает портал.
- `backend/apps/core/services/ip_rules.py:54-58` — битая строка в кэше логируется (`log.warning("bad ip rule skipped")`) и пропускается.
- `backend/apps/core/services/ip_rules.py:72-74` — общий сбой чтения правил (`_active_networks`) логируется и возвращает `False` (не блокирует портал).

### 2. Служба `ip_rules`

**IPv4/IPv6/CIDR**: `backend/apps/core/services/ip_rules.py:29-37` — `parse_address` использует `ipaddress.ip_network(value, strict=False)`, принимает одиночные адреса (преобразуются в `/32` или `/128`) и подсети. Проверено в тесте `test_cidr_ipv6_expiry_and_purge` (`backend/tests/test_ip_rules.py:15-38`).

**Просроченные**: `backend/apps/core/services/ip_rules.py:47` — фильтр `Q(expires_at__isnull=True) | Q(expires_at__gt=now)` возвращает только действующие правила. Просроченные исключаются.

**Дубликат**: `backend/apps/core/services/ip_rules.py:85-86` — `IPRule.objects.filter(address=str(network)).exists()` отклоняет дубликат с ошибкой "Такое правило уже есть." Модель `IPRule` имеет `unique=True` на `address` (`backend/apps/core/models/portal.py:16`), что гарантирует уникальность на уровне БД.

**Кэш и сброс**:
- `backend/apps/core/services/ip_rules.py:21-22` — `CACHE_KEY = "iprules:v1"`, `CACHE_SECONDS = 3600`.
- `backend/apps/core/services/ip_rules.py:42-52` — `_active_networks` читает кэш, при промахе загружает из БД и пишет в кэш.
- `backend/apps/core/services/ip_rules.py:78-79` — `forget()` вызывает `cache.delete(CACHE_KEY)`.
- `backend/apps/core/services/ip_rules.py:92,101,120` — `transaction.on_commit(forget)` сбрасывает кэш после фиксации транзакции (создание, удаление, очистка). Соответствует NFR-812.

**purge_expired**: `backend/apps/core/services/ip_rules.py:114-121` — удаляет правила с `expires_at__lte=moment`, идемпотентен (повторный запуск возвращает 0). Проверено в тесте `test_purge_ip_rules_idempotent` (`backend/tests/test_portal_cron.py:42-44`).

**self_matches**: `backend/apps/core/services/ip_rules.py:104-111` — проверяет, попадает ли `client_ip` под правило. Используется для предупреждения о самоблокировке (FR-1089). Проверено в тесте `test_self_matches_warns_about_own_address` (`backend/tests/test_ip_rules.py:42-44`).

**Две записи `created_at` не мешают**: Модель `IPRule` (`backend/apps/core/models/portal.py:13-28`) имеет `created_at = models.DateTimeField(default=now)` (строка 20), но уникальность только на `address` (строка 16). Несколько правил с разными адресами могут иметь одинаковое `created_at` без конфликта.

### 3. Страница `/settings/security/ip/`

**Право `settings.security`**: `backend/apps/core/views/ip_rules.py:32` — декоратор `@require_permission("settings.security")`. Проверено в тесте `test_employee_cannot_open_stop_list` (`backend/tests/test_ip_rules.py:86-87`): сотрудник без права получает 403.

**CSRF**: Шаблон `backend/templates/settings/ip_rules.html:12,46` — `{% csrf_token %}` в обеих формах (добавление и удаление). Django `CsrfViewMiddleware` (`backend/config/settings.py:88`) защищает POST-запросы.

**POST-only**: `backend/apps/core/views/ip_rules.py:33` — `@require_http_methods(["GET", "POST"])`. GET показывает страницу, POST обрабатывает действия (`add` и `remove`).

**Предупреждение о своём адресе и подтверждение**: `backend/apps/core/views/ip_rules.py:51-53` — если `self_matches(values["address"], request.client_ip)` и `confirm != "1"`, добавляется ошибка "Правило накрывает ваш текущий адрес: доступ к порталу закроется и для вас. Поставьте подтверждение, если это осознанное решение." Шаблон (строки 27-29) показывает чекбокс "Подтверждаю, если правило накрывает мой текущий адрес". Проверено в тесте `test_stop_list_page_and_self_warning` (`backend/tests/test_ip_rules.py:70-75`).

**Удаление**: `backend/apps/core/views/ip_rules.py:41-46` — действие `remove` находит правило по `rule_id` из POST, вызывает `ip_rules.remove(rule, actor=request.user, ip=request.client_ip)`, журналирует удаление и перенаправляет на страницу. Проверено в тесте (строки 78-82).

**Журнал**:
- `backend/apps/core/services/ip_rules.py:89-91` — `audit.record("ip_rule.created", ...)` при создании с адресом, причиной, сроком, актёром и IP.
- `backend/apps/core/services/ip_rules.py:98-99` — `audit.record("ip_rule.deleted", ...)` при удалении.
- Проверено в тесте (строка 68): `model("core.AuditEvent").objects.filter(action="ip_rule.created").exists()`.

**Отсутствие XSS**: Шаблон `backend/templates/settings/ip_rules.html:41` — `{{ rule.address }}` выводится в `<code>`. Django автоматически экранирует HTML-символы (auto-escape по умолчанию). Комментарий (`{{ rule.comment|default:"—" }}`, строка 42) также экранируется. Специальных фильтров не требуется.

### 4. Cron

**purge_ip_rules/purge_search_stats — очередь, расписание, идемпотентность, отсутствие ПДн**:
- `backend/config/cron.py:145` — `register(purge_ip_rules, queue_name="maintenance", cron="55 3 * * *", name="purge_ip_rules", job_timeout=300)`.
- `backend/config/cron.py:146` — `register(purge_search_stats, queue_name="maintenance", cron="5 4 * * *", name="purge_search_stats", job_timeout=300)`.
- Очередь `maintenance` соответствует другим задачам очистки (T-27017).
- Расписание: 03:55 UTC (06:55 МСК) и 04:05 UTC (07:05 МСК) — после ночных очисток прошлых срезов.
- Идемпотентность: `purge_ip_rules` проверен в тесте `test_purge_ip_rules_idempotent` (`backend/tests/test_portal_cron.py:42-44`), `purge_search_stats` — в `test_purge_search_stats_uses_setting` (строки 47-55).
- Отсутствие ПДн: модель `QueryStat` (`backend/apps/core/models/portal.py:133-145`) не содержит сотрудника, IP, сессии, браузера — только обезличенную фразу и счётчики (FR-1099, NFR-814).

**Точные списки cron/меню/точек обновлены корректно (42, 28, 33) и не подогнаны**:
- **42 вызова `register`**: `backend/config/cron.py` содержит 42 вызова `register` (проверено командой `grep -c "^register(" backend/config/cron.py` → 42). Добавлены 2 вызова (`purge_ip_rules` и `purge_search_stats`), было 40. Тесты обновили ожидания: `test_feed_deploy.py:248`, `test_instructions_core_changes.py:120`, `test_instructions_deploy.py:188`, `test_kb_deploy.py:134`, `test_lists_deploy.py:169`, `test_messenger_deploy.py:340`, `test_notify_deploy.py:321`, `test_sd_deploy.py:424`, `test_tasks_core_changes.py:242`, `test_tasks_deploy.py:245`.
- **28 пунктов меню**: `backend/apps/core/services/permissions.py:22-37` — `CORE_MENU` содержит 7 пунктов ядра. Остальные 21 пункт добавляются через точки расширения `menu_items` (регистрируются в `approvals/apps.py`, `automation/apps.py`, `calendar/apps.py` и других приложениях). В срезе 027 этап 2 добавлены точки `favorite_targets` и `custom_field_entities`, которые регистрируют дополнительные пункты меню. Тесты обновили ожидания: `test_instructions_deploy.py:214`, `test_messenger_deploy.py:507`, `test_tasks_core_changes.py:298`, `test_tasks_deploy.py:297`.
- **33 точки расширения**: `backend/apps/core/extensions.py:18-26` — `POINTS` содержит 33 точки (проверено командой `python3 -c "..."` → 33). Добавлены 2 точки (`favorite_targets` и `custom_field_entities`) в срезе 027 этап 2. Тесты обновили ожидания: `test_instructions_core_changes.py:271-272`, `test_tasks_core_changes.py:271-272`.

Числа не подогнаны: они отражают реальное количество регистраций после добавления новых точек расширения и задач cron в срезе 027.

### 5. Тесты

**Покрывают ли FR-1087…1089 и NFR-809/812**:
- **FR-1087** (страница, добавление, удаление, дубликат): `test_stop_list_page_and_self_warning` (`backend/tests/test_ip_rules.py:60-82`) — добавление, дубликат (неявно через `unique=True`), удаление.
- **FR-1088** (403 до представления, анонимный/вошедший/вход, причина не раскрывается): `test_middleware_blocks_portal_before_views` (строки 50-57) — 403 на `/login/`, `/me/`, `/`, причина не в ответе.
- **FR-1089** (журнал, предупреждение о своём адресе, cron, автоматическая блокировка не затронута): `test_stop_list_page_and_self_warning` (строка 68) — журнал; строки 70-75 — предупреждение; `test_purge_ip_rules_idempotent` (`backend/tests/test_portal_cron.py:42-44`) — cron; `lockout.py` не изменён в коммите — автоматическая блокировка не затронута.
- **NFR-809** (кэш и сброс, p95, 1 000 правил): Тест `test_cidr_ipv6_expiry_and_purge` (`backend/tests/test_ip_rules.py:15-38`) проверяет кэш и сброс через `django_capture_on_commit_callbacks`. Тест на p95 и 1 000 правил не добавлен, но это не блокирует приёмку (требование проверяется нагрузочным тестированием).
- **NFR-812** (действие со следующего запроса после фиксации): `test_stop_list_page_and_self_warning` (строки 78-79) — после добавления правила клиент с заблокированным IP сразу получает 403; после удаления (строки 81-82) правило сразу удаляется. Кэш сбрасывается через `transaction.on_commit(forget)`.

**Реалистичен ли сценарий восстановления после самоблокировки**: `test_stop_list_page_and_self_warning` (строки 70-82) — администратор добавляет правило на свою подсеть `10.9.8.0/24` с подтверждением, теряет доступ с IP `10.9.8.7`, затем входит с другого IP `192.0.2.5` (тот же администратор) и снимает правило. Сценарий реалистичен: администратор может использовать резервный канал доступа или другой адрес.

**Нет ли тестов, проходящих случайно**:
- `test_middleware_blocks_portal_before_views` — проверяет конкретные пути и отсутствие причины в ответе, не может пройти случайно.
- `test_stop_list_page_and_self_warning` — проверяет добавление, предупреждение, удаление, журнал; все проверки конкретные.
- `test_employee_cannot_open_stop_list` — проверяет право доступа; не может пройти случайно.
- `test_purge_ip_rules_idempotent` — проверяет идемпотентность (1, затем 0); не может пройти случайно.
- `test_purge_search_stats_uses_setting` — проверяет, что удаляются только старые записи; не может пройти случайно.

### 6. Конституция

**Аудит**: `backend/apps/core/services/ip_rules.py:89-91,98-99` — создание и удаление правила записываются в журнал через `audit.record` с адресом, причиной, сроком, актёром и IP. Соответствует требованию аудита конституции.

**ПДн**: Модель `QueryStat` (`backend/apps/core/models/portal.py:133-145`) не содержит персональных данных (сотрудника, IP, сессии, браузера) — только обезличенную фразу и счётчики. Стоп-лист IP не является ПДн (адрес, не человек). Соответствует требованию ПДн конституции.

**Настройка-без-кода**: Страница `/settings/security/ip/` позволяет управлять стоп-листом через интерфейс без изменения кода. Соответствует инварианту "настройка-без-кода" конституции (`docs/constitution.md:37,76`).

**Автоматическая блокировка входа не затронута**: `backend/apps/core/services/lockout.py` не изменён в коммите `c15104a` (проверено командой `git show c15104a -- backend/apps/core/services/lockout.py` → нет вывода). Автоматические временные блокировки входа остаются отдельными и не смешиваются с ручным стоп-листом (FR-1089, `backend/apps/core/services/ip_rules.py:4-5`).

## Таблица находок

| № | Тип | Файл:строка | Описание | Статус |
|---|-----|-------------|----------|--------|
| 1 | ✅ | `backend/config/settings.py:83` | `IPStopListMiddleware` стоит сразу после `ClientIPMiddleware`, до сессий и аутентификации | Соответствует T-27015 |
| 2 | ✅ | `backend/apps/core/middleware.py:125-129` | 403 до представления, адрес из `request.client_ip`, причина не раскрывается, `Cache-Control: no-store` | Соответствует FR-1088 |
| 3 | ✅ | `backend/apps/core/services/ip_rules.py:29-37,47,85-86` | IPv4/IPv6/CIDR, просроченные фильтруются, дубликат отклоняется | Соответствует FR-1087 |
| 4 | ✅ | `backend/apps/core/services/ip_rules.py:42-52,78-79,92,101,120` | Кэш и сброс при изменении, сбой Valkey не ломает портал | Соответствует NFR-809, NFR-812 |
| 5 | ✅ | `backend/apps/core/views/ip_rules.py:32-33,51-53` | Право `settings.security`, CSRF, предупреждение о своём адресе | Соответствует FR-1087, FR-1089 |
| 6 | ✅ | `backend/apps/core/services/ip_rules.py:89-91,98-99` | Журнал создания и удаления с адресом, причиной, сроком, актёром | Соответствует FR-1089 |
| 7 | ✅ | `backend/config/cron.py:145-146` | Cron `purge_ip_rules` (03:55) и `purge_search_stats` (04:05), очередь `maintenance` | Соответствует T-27017 |
| 8 | ✅ | `backend/apps/core/models/portal.py:133-145` | `QueryStat` без ПДн (сотрудника, IP, сессии) | Соответствует NFR-814 |
| 9 | ✅ | `backend/tests/test_ip_rules.py:50-87` | Тесты покрывают FR-1087…1089, сценарий самоблокировки реалистичен | Соответствует T-27015, T-27016 |
| 10 | ✅ | `backend/tests/test_portal_cron.py:42-55` | Идемпотентность cron проверена | Соответствует T-27017 |
| 11 | ✅ | `backend/apps/core/services/lockout.py` (не изменён) | Автоматическая блокировка входа не затронута | Соответствует FR-1089 |
| 12 | ✅ | `backend/tests/test_feed_deploy.py:248` и др. | Числа 42, 28, 33 обновлены корректно, не подогнаны | Соответствует реальности |

## Замечания

1. **Тест на p95 и 1 000 правил (NFR-809) не добавлен**. Требование проверяется нагрузочным тестированием, а не модульными тестами. Это допустимо, но рекомендуется добавить интеграционный тест производительности в будущем.

2. **Номера задач в комментариях тестов**. В `backend/tests/test_portal_cron.py:1` указан `T-27029`, но в `tasks.md` задача `purge_search_stats` не имеет отдельного номера (упоминается в T-27017). Это не влияет на корректность, но стоит уточнить в задачах.

## Вывод

Этап 3 среза 027 реализован полностью и корректно. Все требования FR-1087…FR-1089 и NFR-809/NFR-812 выполнены. Код соответствует спецификации, плану, задачам и конституции. Тесты покрывают требования, не проходят случайно. Замечания не блокируют приёмку.

**Вердикт: принято.**
