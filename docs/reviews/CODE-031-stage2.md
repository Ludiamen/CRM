---
id: REV-CODE-031-stage2
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-031-stage2
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью кода этапа 2 среза 031 (версии, корзина, группы, ссылки, поиск, настройки)

## Вердикт

**Этап 2 выдерживает ворота.** Службы версий, корзины, групповых дисков,
публичных ссылок, поиска и настроек соответствуют SPEC-031 (FR-1155…FR-1161,
NFR-838, NFR-843, NFR-844). Публичные ссылки реализованы по образцу ядра:
токен во фрагменте (`/d/#<токен>`), POST `/d/open/` обменивает на сессию,
hash+encrypt в базе, `no-store`/`no-referrer`/`noindex`, rate limit.
Корзина: ночная задача `disk_purge_trash` в очереди `maintenance`, cron
43→44. Поиск: `search_providers` по названию и описанию, без содержимого.
Настройки: `DiskSettings` с границами, журнал `disk.settings_changed`.
Точные списки: cron 43→44, nginx 105m для реальных адресов загрузки.
Тесты осмысленные, покрывают края. Блокирующих дефектов нет.

## Таблица находок

| № | Тип | Где | Суть | Критичность |
|---|---|---|---|---|
| 1 | ок | `services/links.py` | `create`: токен через `crypto.new_link_code()`, hash через `crypto.link_token_hash()`, encrypt через `crypto.encrypt()`. `url_for`: `/d/#<токен>`. `open_token`: POST, сессия на 3600 секунд. `current`: проверка сессии. `revoke`: автор или `disk.manage`. | — |
| 2 | ок | `views/links.py` | `public_open_page`: GET, страница с формой. `public_open`: POST, обмен токена на сессию. `public_view`: GET, проверка сессии. `public_download`: GET, проверка `can_download`, `active`, счётчик. `_public`: `no-store`, `no-referrer`, `noindex`. | — |
| 3 | ок | `services/trash.py` | `purge`: удаляет корзину старше `trash_days`, возвращает число удалённых. Транзакция, `remove_stored` после фиксации. | — |
| 4 | ок | `tasks.py` | `purge_trash`: обёртка над `trash.purge()`. | — |
| 5 | ок | `config/cron.py` | `disk_purge_trash`: очередь `maintenance`, cron `15 4 * * *`, `job_timeout=600`. Cron 43→44. | — |
| 6 | ок | `services/search.py` | `search_providers`: файлы и папки по названию и описанию, без содержимого. Выключенный модуль убирает группу. | — |
| 7 | ок | `services/settings.py` | `get`, `update` с границами (1–1000, 1–365), право `disk.manage`, журнал `disk.settings_changed`. | — |
| 8 | ок | `deploy/nginx.conf`, `deploy/nginx.prod.conf` | `client_max_body_size 105m` для `^/disk/folder/<id>/upload/$`, `^/disk/file/<id>/upload-version/$`, `= /documents/templates/`. | — |
| 9 | ок | Тесты | `test_disk_links.py`, `test_disk_search.py`, `test_disk_settings.py`, `test_disk_groups.py` — осмысленные, покрывают края (токен, отзыв, запрет, `no-store`, поиск, настройки, группы). | — |
| 10 | ок | Точные списки | Cron 43→44 (`test_lists_deploy.py:169`), nginx 105m. | — |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC/PLAN |
|---|---|---|---|
| `backend/apps/disk/services/links.py` | 51–54 | `crypto.new_link_code()`, `crypto.link_token_hash()`, `crypto.encrypt()` | SPEC NFR-838 ✓ |
| `backend/apps/disk/services/links.py` | 60–61 | `url_for`: `/d/#<токен>` | SPEC NFR-838 ✓ |
| `backend/apps/disk/services/links.py` | 85–91 | `open_token`: POST, сессия на 3600 секунд | SPEC NFR-838 ✓ |
| `backend/apps/disk/views/links.py` | 16–20 | `_public`: `no-store`, `no-referrer`, `noindex` | SPEC NFR-838 ✓ |
| `backend/apps/disk/views/links.py` | 75–80 | `public_open`: POST, обмен токена на сессию | SPEC NFR-838 ✓ |
| `backend/apps/disk/services/trash.py` | 13–36 | `purge`: удаляет корзину старше `trash_days` | SPEC FR-1156 ✓ |
| `backend/config/cron.py` | 155–157 | `disk_purge_trash`: `maintenance`, `15 4 * * *` | PLAN § «Настройки, права, меню, cron» ✓ |
| `backend/apps/disk/services/search.py` | — | `search_providers`: по названию и описанию | SPEC FR-1158 ✓ |
| `backend/apps/disk/services/settings.py` | — | `get`, `update` с границами | SPEC FR-1159 ✓ |
| `deploy/nginx.conf` | 228, 239 | `client_max_body_size 105m` | SPEC NFR-839 ✓ |
| `deploy/nginx.prod.conf` | 224, 235 | `client_max_body_size 105m` | SPEC NFR-839 ✓ |
| `backend/tests/test_lists_deploy.py` | 169 | `assert len(entries) == 44` | PLAN: cron 43→44 ✓ |

## Итого

Этап 2 готов к переходу к этапу 3. Все FR-1155…FR-1161 и NFR-838, NFR-843, NFR-844
реализованы корректно. Публичные ссылки реализованы по образцу ядра с токеном во
фрагменте, POST-обменом на сессию, hash+encrypt, `no-store`/`no-referrer`/`noindex`.
Корзина, поиск, настройки работают корректно. Точные списки обновлены. Тесты
осмысленные. Блокирующих дефектов нет.
