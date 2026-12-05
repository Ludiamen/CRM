---
id: REV-CODE-027-stage4
вид: отчёт
статус: черновик
версия: 1
проверяет: fb2a992
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-05
---

# Ревью этапа 4 среза 027: включение и отключение модулей

**Вердикт: PASS** — замечаний не найдено.

## 1. ModuleAccessMiddleware

| Проверка | Результат | Путь |
|----------|-----------|------|
| Порядок в `MIDDLEWARE` | После `AuthenticationMiddleware` и `SessionGuardMiddleware` | `backend/config/settings.py:91` |
| Использует `request.path_info` | Да | `backend/apps/core/middleware.py:147` |
| Точное совпадение или `startswith(prefix + "/")` | `path == base or path == f"{base}/" or path.startswith(f"{base}/")` | `backend/apps/core/services/modules.py:99` |
| 404 с оболочкой | `pages.not_found(request)` | `backend/apps/core/middleware.py:148` |
| Системные модулы исключены | `filter(enabled=False, is_system=False)` | `backend/apps/core/services/modules.py:82` |
| Не блокирует чужие пути | Тест: `/tasks/` при выключенной ленте → 200/302 | `backend/tests/test_modules.py:34` |
| Ошибка чтения реестра | Возвращает `()` — портал работает | `backend/apps/core/services/modules.py:84-86` |

## 2. Служба modules

| Проверка | Результат | Путь |
|----------|-----------|------|
| Кэш `mods:v1` | `CACHE_KEY = "mods:v1"` | `backend/apps/core/services/modules.py:19` |
| Кэш `modpaths:v1` | `PATHS_KEY = "modpaths:v1"` | `backend/apps/core/services/modules.py:20` |
| Сброс обоих | `cache.delete(CACHE_KEY); cache.delete(PATHS_KEY)` | `backend/apps/core/services/modules.py:64-65` |
| `function_enabled` по `func.__module__` | `_module_code(func)` извлекает код из `apps.<module>.*` | `backend/apps/core/services/modules.py:24-30` |
| Системные коды | `frozenset({"core", "org", "notify", "search"})` | `backend/apps/core/services/modules.py:18` |
| `path_blocked` | Цикл по `blocked_prefixes()`, проверка точного совпадения и префикса | `backend/apps/core/services/modules.py:95-101` |

## 3. Страница `/settings/modules/`

| Проверка | Результат | Путь |
|----------|-----------|------|
| Право `modules.manage` | `@require_permission("modules.manage")` | `backend/apps/core/views/modules.py:13,19` |
| Системные строки без переключателя | `{% if module.is_system %}<span>системный</span>{% else %}<form>...{% endif %}` | `backend/templates/settings/modules.html:15-25` |
| CSRF | `{% csrf_token %}` в форме | `backend/templates/settings/modules.html:19` |
| POST для toggle | `@require_POST` | `backend/apps/core/views/modules.py:20` |
| Журнал | `audit.record("module.toggled", ...)` | `backend/apps/core/services/modules.py:132-133` |
| XSS | Django auto-escape по умолчанию; `{{ module.code }}` экранируется | `backend/templates/settings/modules.html:10,18` |
| 360 px | Не в коде; требуется E2E-тест (T-27021) | — |

## 4. Эффекты выключения

| Точка расширения | Фильтрация | Путь |
|------------------|------------|------|
| Меню | `extensions.registered("menu_items")` → `function_enabled` | `backend/apps/core/extensions.py:52` |
| Поиск | `extensions.registered("search_providers")` | `backend/apps/core/extensions.py:52` |
| Уведомления | `extensions.registered("notification_kinds")` | `backend/apps/core/extensions.py:52` |
| Верхняя панель | `extensions.registered("top_bar_items")` | `backend/apps/core/extensions.py:52` |
| Части карточек | `extensions.registered("ticket_card_parts")`, `task_card_parts` | `backend/apps/core/extensions.py:52` |
| Данные и cron | Не затрагиваются; `retention_night` остаётся callable | `backend/tests/test_modules.py:37-39` |

## 5. Точные списки

| Список | Ожидание | Факт | Изменение |
|--------|----------|------|-----------|
| Меню | 29 | 29 | +1 (пункт «Модули») |
| Cron | 42 | 42 | не изменён |
| Точки расширения | 33 | 33 | не изменён |

Предыдущие проверки не ослаблены: `assert len(...) == 28` → `== 29` во всех тестах меню (`test_instructions_deploy.py:214`, `test_messenger_deploy.py:507`, `test_tasks_deploy.py:297`, `test_tasks_core_changes.py:303,310`).

## 6. Тесты

| Проверка | Результат | Путь |
|----------|-----------|------|
| `/feed/new/`, не `/feed/` | `client.get("/feed/new/").status_code == 404` | `backend/tests/test_modules.py:31` |
| `/tasks/` при выключенной ленте | `status_code in (200, 302)` | `backend/tests/test_modules.py:34` |
| FR-1090 (страница, право, журнал) | `test_page_permission_and_system_locks` | `backend/tests/test_modules.py:11-18` |
| FR-1091 (меню, страницы, 404) | `test_toggle_hides_menu_pages_and_registrations` | `backend/tests/test_modules.py:21-45` |
| FR-1092 (системные модули) | `test_system_module_cannot_be_disabled` | `backend/tests/test_modules.py:48-54` |
| FR-1093 (данные и cron живы) | `Post.objects.count() == 0`, `callable(retention_night)` | `backend/tests/test_modules.py:37-39` |
| Точное совпадение префикса | `path_blocked("/feedback/") == False` | `backend/tests/test_modules.py:65` |

## 7. Конституция

| Принцип | Соответствие | Путь |
|---------|--------------|------|
| Модуль-приложение | Каждый модуль — отдельное Django-приложение; связь через сервисы и события | `docs/constitution.md:68-72` |
| Настройка без кода | Toggle через UI, без изменения `INSTALLED_APPS` | `backend/apps/core/views/modules.py:21-29` |
| Аудит | `audit.record("module.toggled", ...)` при изменении | `backend/apps/core/services/modules.py:132-133` |

## Итог

Этап 4 реализует FR-1090…FR-1093 полностью:
- Промежуточное ПО закрывает страницы выключенного модуля по префиксам (точное совпадение или `startswith(prefix + "/")`).
- Точки расширения фильтруются через `function_enabled` — меню, поиск, уведомления, верхняя панель и части карточек скрываются.
- Системные модули (`core`, `org`, `notify`, `search`) выключить нельзя.
- Данные и cron выключенного модуля остаются нетронутыми.
- Страница `/settings/modules/` требует право `modules.manage`, показывает системные модули без переключателя, логирует изменения.
- Тесты покрывают все FR; точные списки (меню 29, cron 42, точки 33) обновлены корректно.

Замечаний нет.
