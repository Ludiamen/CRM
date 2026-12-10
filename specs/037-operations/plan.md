---
id: PLAN-037
вид: план
статус: утверждён
версия: 1
зависит_от: SPEC-037, ADR-0037
основан_на: SPEC-037 sha256:3764c0c2d4bd9cfd090ac8948c2164956fe2fdefc9135643ac938701dce951e0
подпись: Максим | 2026-12-10T21:42+03:00 | sha256:1b85066c44969d4e8598de0bcc2516fd0f7fce5b06e55dbd1a7de4be850ae764
---

# План среза 037: эксплуатация и надёжность

## Сверка с конституцией

| Инвариант | Как соблюдается | Нарушение |
|---|---|---|
| секреты-вне-кода | Ключ `age`, адреса allowlist и путь вывоза — в `.env`; в документах `***`; ключ монтируется файлом только в службу `backup` | нет |
| секреты-в-url | `/health/deep/` не содержит секретов в адресе; ключ копий в URL не попадает | нет |
| стек-бэкенд | Новых фреймворков и планировщиков нет: проверки — Django-представление, периодика — `rq cron` | нет |
| интеграции-через-адаптеры | Внешняя система (Zabbix) только опрашивает портал; портал наружу ничего не шлёт, отказ Zabbix не влияет на страницы | нет |
| бесплатные-компоненты | `age` — BSD-3-Clause, `zabbix-agent` — внешний GPLv2; новых Python-пакетов нет | нет |
| аудит-изменений | Журналы выкладок и эксплуатации только дополняются | нет |
| модуль-приложение | Проверка здоровья — служба `apps.core.services.health`, без импорта чужих моделей; чтение маркеров — файлы | нет |
| тест-на-требование | У каждого FR есть тест или стендовая проверка (раздел «Проверка») | нет |

## Технический контекст

- Django 5.x, PostgreSQL 17, Valkey + RQ 2.12, nginx, Docker Compose. Новых
  Python-зависимостей нет: `ipaddress`, `json`, `hashlib` — стандартная
  библиотека.
- Код — `backend/` (проверка здоровья, heartbeat, формат журналов) и
  `deploy/` (службы, копии, nginx, скрипты выпуска). Миграций нет.
- Клиентский адрес уже есть: `request.client_ip` (`ClientIPMiddleware`,
  `backend/apps/core/middleware.py:65-73`) с доверием только
  `TRUSTED_PROXIES`; nginx после `real_ip` передаёт `X-Forwarded-For`
  (`deploy/nginx.conf:24-28,122`). Поэтому allowlist сравнивается с
  `request.client_ip`, а не с сырым заголовком.
- RQ хранит heartbeat рабочих процессов сам (`rq.Worker.all()`,
  используется в `backend/tests/e2e/test_e11_failures.py:179`); для
  `scheduler` и `notify-poller` нужны собственные ключи.

## Модель данных

Моделей Django срез не добавляет, миграций нет. Новые данные — файлы
маркеров и ключи Valkey:

- `/backup-status/last-backup.json` — `{"date": "2026-12-10", "ok": true,
  "finished": "2026-12-10T01:31:12+03:00", "files": [{"name": "crm-…dump",
  "size": 123, "sha256": "…"}, …]}`. Пишется атомарно (временный файл +
  `mv`) в конце успешной ночной копии. Том `backup-status` — отдельный от
  `backups`: в `web` попадают только маркеры, а не дампы с ПДн.
- `/backup-status/last-verify.json` — `{"date": …, "ok": true, "result": "…"}`,
  еженедельная проверка целостности.
- `/backup-status/last-export.json` — `{"date": …, "source_date": …,
  "encrypted": true, "files": [...]}`. Пишется после успешного вывоза; копия
  маркера — на сетевом хранилище.
- Valkey: `crm:heartbeat:scheduler` и `crm:heartbeat:notify_poller` со
  сроком 180 с; пишутся не реже раза в минуту.
- Счётчики не меняются: права 37, `POINTS` 34, меню 37, уведомления 66,
  `StoredFile` 11; cron **47 → 48** (`platform_heartbeat`).

## Контракты

- `GET /health/` — без изменений: `200 ok`, без обращения к базе, ≤50 мс.
- `GET /health/deep/` — новый адрес, только с адресов `HEALTH_ALLOWED_IPS`
  (список IP/CIDR через запятую); пустой список или чужой адрес — `404`.
  Ответ `application/json`, `Cache-Control: no-store`:

  ```
  {"status": "ok|fail",
   "checks": {"db": true, "valkey": true, "queues": true,
              "workers": true, "scheduler": true, "notify_poller": true,
              "backup": true, "backup_today": true, "export_ok": true},
   "metrics": {"queues": {"mail": 0, …}, "failed_jobs": 0,
               "last_backup_age_seconds": 3600,
               "last_export_age_seconds": 7200},
   "time": "2026-12-10T10:00:00+03:00"}
  ```

  `200` — все проверки истинны, `503` — любая ложна. Версий, адресов служб,
  имён файлов и секретов в ответе нет. Таймауты: база — 2 с, Valkey — 2 с,
  ответ целиком ≤3 с.
- Проверки: `SELECT 1`; `PING` Valkey; наличие очередей RQ; heartbeat
  рабочих процессов моложе 120 с; ключи `scheduler`/`notify_poller`
  моложе 180 с; маркер копии моложе 26 ч, `backup_today` — маркер за
  сегодняшнюю дату; `export_ok` — вывоз не старше последнего рабочего дня
  по рабочему календарю (`apps.org`), поэтому выходные не дают ложного
  отказа; в рабочий день после 10:00 требуется вывоз за сегодня.
- Маркеры читаются из тома `backup-status`, смонтированного в
  `web`/`web-heavy` только для чтения; дампы и архивы (`backups`) в `web` не
  монтируются.

## Интеграции

- Zabbix (внешний) опрашивает `/health/deep/` через прокси администратора;
  элементы и триггеры настраиваются на стороне Zabbix по runbook. Портал
  наружу не ходит, ПДн не передаются.
- Уведомления об аварии идут штатными каналами Zabbix (почта, Telegram,
  MAX) — решение владельца; портал в рассылке не участвует.

## Изменения по файлам

### Backend

1. `backend/apps/core/services/health.py` — служба проверок: allowlist,
   `SELECT 1`, Valkey, очереди, heartbeat RQ и ключей, чтение маркеров,
   сборка JSON; все внешние вызовы с таймаутом.
2. `backend/apps/core/views/pages.py` — `health_deep` (GET, 404 вне
   allowlist, 200/503, `no-store`).
3. `backend/apps/core/urls.py` — маршрут `health/deep/`.
4. `backend/apps/core/tasks.py` — `platform_heartbeat`: пишет только ключ
   `crm:heartbeat:scheduler` с TTL 180 с. Ключ `notify_poller` задание не
   трогает — иначе зависший поллер выглядел бы живым и проверка FR-1228
   стала бы ложной.
5. `backend/config/cron.py` — регистрация `platform_heartbeat` каждую
   минуту, очередь `maintenance`, `job_timeout=60`; cron 47 → 48.
6. `backend/apps/notify/management/commands/notify_poll.py` — обновление
   `crm:heartbeat:notify_poller` на каждом шаге цикла.
7. `backend/config/settings.py` — `HEALTH_ALLOWED_IPS` (список IP/CIDR),
   путь тома статуса копий; JSON-форматтер в `LOGGING`.
8. `backend/config/log_format.py` — `JsonFormatter`: поля `time`, `level`,
   `logger`, `message`, `path`, `method`, `status`; текст исключения
   по-прежнему не пишется (решение 64, срез 006), ключи и токены в журнал
   не попадают (NFR-312).

### Deploy

9. `deploy/backup/backup.sh` — sha256 каждого артефакта, атомарный маркер
   в томе `backup-status`, успех только при трёх файлах; хранение 14 дней
   локально не меняется.
10. `deploy/backup/verify.sh` — новый: `pg_restore --list` дампа,
    `tar -tzf` архивов, маркер `last-verify.json`; ненулевой код при ошибке.
11. `deploy/backup/export.sh` — новый: проверка sha256, шифрование `age`,
    атомарная запись в `BACKUP_EXPORT_DIR`, маркер, ротация 90 дней с
    правилом «не удалять последнюю успешную и текущую копию» (FR-1234);
    без ключа `BACKUP_AGE_KEY_FILE` отказ.
12. `deploy/backup/Dockerfile` — `postgres:17-alpine` + `age`; служба
    `backup` собирается из него.
13. `deploy/backup/crontab` — добавляется `0 3 * * 0 sh /backup/verify.sh`
    (воскресенье 03:00 MSK).
14. `deploy/docker-compose.yml` — общий якорь `x-logging`
    (`json-file`, `max-size 10m`, `max-file 5`) у всех служб; образы
    `crm-portal:${IMAGE_TAG:-local}` и `crm-portal-nginx:${IMAGE_TAG:-local}`;
    `backup` — сборка; новый том `backup-status` (маркеры) монтируется в
    `backup` на запись, в `web`/`web-heavy` только для чтения; дампы
    `backups` в `web` не монтируются; переменные `HEALTH_ALLOWED_IPS`,
    `BACKUP_EXPORT_DIR`, `BACKUP_AGE_KEY_FILE`; healthcheck у `scheduler`
    и `notify-poller` (ключ Valkey свежее 180 с) и у `backup` (маркер
    ночной копии не старше 26 ч) — как в ADR.
15. `deploy/nginx.conf`, `deploy/nginx.prod.conf` — `log_format portal
    escape=json` с `$uri` и без запрещённых переменных (куки, `$args`,
    `$request_uri`, тело, `Authorization`, Referer).
16. `deploy/release.sh` — сборка образа с тегом версии, `migrate`,
    пересоздание `web`/`web-heavy`/работников/`scheduler`, `restart nginx`,
    health-gate, запись в `docs/ops/releases.md`.
17. `deploy/rollback.sh <тег>` — возврат предыдущего образа, пересоздание,
    `restart nginx`, health-gate, запись в журнал; миграции не откатываются.
18. `deploy/.env.example` — `HEALTH_ALLOWED_IPS`, `BACKUP_EXPORT_DIR`,
    `BACKUP_AGE_KEY_FILE`, комментарий к `IMAGE_TAG`; значений секретов нет.
19. `deploy/RESTORE.md` — раздел о вывезенных копиях, ключе `age` и
    восстановлении из зашифрованной копии.

### Документы

20. `docs/ops/runbook.md` — точные команды выпуска/отката, соответствие
    алертов проверкам, работа с ключом `age`.
21. `docs/ops/releases.md` — новый журнал выкладок (шапка и правила).
22. `docs/ops/incidents.md` — новый журнал эксплуатации (шапка и правила).

### Тесты

23. `backend/tests/test_ops_health.py` — allowlist (свой/чужой адрес,
    подделка `X-Forwarded-For` с недоверенного адреса), 404 при пустом
    списке, 200 при норме, 503 при отказе каждой проверки, отсутствие
    секретов и адресов служб в ответе, таймауты.
24. `backend/tests/test_ops_deploy.py` — маркеры и sha256 в `backup.sh`;
    `verify.sh` и `export.sh` (наличие, ключ, шифрование, ротация 90 дней,
    сохранение последней успешной копии); crontab; `x-logging` у всех служб;
    теги `IMAGE_TAG`; том `backup-status` и отсутствие `backups` в `web`;
    healthcheck `scheduler`/`notify-poller`/`backup`; `release.sh` /
    `rollback.sh` (порядок шагов, `migrate` до пересоздания, `restart
    nginx`, журнал); новые переменные в `.env.example`.
25. `backend/tests/test_ops_logs.py` — JSON-формат Django валиден, поля
    есть, текста исключения нет; формат nginx — валидный JSON-шаблон с
    `$uri` и без запрещённых переменных.
26. `backend/tests/test_ops_heartbeat.py` — `platform_heartbeat` пишет
    только ключ `scheduler` с TTL и не создаёт ключ `notify_poller`;
    `notify_poll` обновляет свой ключ.

## Порядок этапов

1. **Подготовка:** `.env.example`, якорь `x-logging`, теги образов,
   том `backup-status`; тесты конфигурации (RED).
2. **Наблюдение:** служба проверок, `/health/deep/`, heartbeat
   `scheduler`/`notify-poller`, cron 48; тесты (RED → GREEN).
3. **Копии:** маркеры и sha256, `verify.sh`, `export.sh`, образ `backup`,
   crontab; тесты (RED → GREEN); ручной прогон на стенде.
4. **Журналы:** JSON-формат Django и nginx, лимиты; тесты.
5. **Выпуск:** `release.sh`, `rollback.sh`, журнал выкладок; тесты;
   прогон выпуска и отката на стенде двумя тегами.
6. **Стенд и приёмка:** сквозные проверки сценариев спеки, дымовой проход
   в браузере, отчёт приёмки.

Каждый этап заканчивается независимым ревью и коммитом; общий файл
(`deploy/docker-compose.yml`, `backend/config/settings.py`,
`backend/config/cron.py`) — один автор за раз. Прогоны с общей базой — под
замком `crm-work/slice037/test.lock`; долгие — `systemd-run --user`.

## Проверка

| Требование | Чем закрывается |
|---|---|
| FR-1224…FR-1229 | `test_ops_health.py`, `test_ops_heartbeat.py`, стендовая проверка `curl` |
| FR-1230…FR-1237 | `test_ops_deploy.py`, ручной прогон `backup.sh`/`verify.sh`/`export.sh` на стенде |
| FR-1238, FR-1239 | `test_ops_logs.py`, `test_ops_deploy.py` (`x-logging`) |
| FR-1240…FR-1242 | `test_ops_deploy.py`, прогон `release.sh` и `rollback.sh` на стенде |
| FR-1243 | `docs/ops/runbook.md`, ревью документа |
| NFR-881…NFR-886 | замер `curl` (≤3 с и ≤50 мс), проверка JSON-журналов, отсутствие секретов |

Дополнительно: `python3 tools/sdd.py проверить`, `python3 -m unittest
discover -s tools`, полный pytest на PostgreSQL, дымовой проход Playwright
(вход, список заявок, `/health/`) — интерфейс срез не меняет, поэтому
достаточно одного браузера.

## Риски

- **Обход allowlist подделкой `X-Forwarded-For`** — средняя — сравнивать с
  `request.client_ip` (доверие только `TRUSTED_PROXIES`), тест с подделкой
  заголовка с недоверенного адреса; прокси обязан перезаписывать заголовок.
- **Длительность `pg_dump` и порог 02:30** — средняя — порог события
  настраивается; на стенде замерить, на боевом уточнить после первого
  прогона.
- **Потеря ключа `age`** — высокая по последствиям — ключ у владельца,
  отдельная защищённая копия, без ключа вывоз не выполняется.
- **Человеческий фактор ручного вывоза** — средняя — алерт «не вывезено к
  10:00», ежедневная проверка в runbook.
- **JSON-журнал ломает существующий тест nginx** — низкая — сохранить
  `$uri`, не вводить запрещённые переменные, тест не менять.
- **Доступ к дампам через `web`** — средняя — в `web` монтируется только
  том `backup-status` с маркерами; дампы и архивы с ПДн остаются в `backups`
  и в процессах портала не видны.
- **Смена образа `backup`** — низкая — пересборка и ручной прогон на
  стенде до приёмки.
- **Скрипт выпуска на боевом контуре** — средняя — сначала прогон на
  стенде двумя тегами; боевые действия выполняет только владелец.

## Лицензии

- `age` — BSD-3-Clause, ставится в образ `backup` пакетом Alpine.
- `zabbix-agent` — внешний компонент GPLv2, в поставку портала не входит.
- Новых Python-пакетов нет.