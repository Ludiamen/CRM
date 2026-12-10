---
id: TASKS-037
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-037
основан_на: PLAN-037 sha256:1b85066c44969d4e8598de0bcc2516fd0f7fce5b06e55dbd1a7de4be850ae764
подпись: Максим | 2026-12-10T21:42+03:00 | sha256:71df5e6061de2d38566d2d576b620e7a50fa501b7104995c014db8970f38ffdf
---

# Задачи среза 037

Этапы идут последовательно; следующий этап не начинается, пока предыдущий не
закрыт независимым ревью. Внутри этапа сначала падающие тесты (RED), затем
реализация до зелёного (GREEN). Общие файлы
`deploy/docker-compose.yml`, `backend/config/settings.py` и
`backend/config/cron.py` — один автор за раз. Прогоны с общей базой — под
замком `crm-work/slice037/test.lock`; долгие — `systemd-run --user`. Стенд не
сбрасывается без решения владельца; ключи и секреты в отчётах — `***`.

## Этап 1 — подготовка окружения

- [x] T-37001 [code] `deploy/.env.example`: `HEALTH_ALLOWED_IPS`,
  `BACKUP_EXPORT_DIR`, `BACKUP_AGE_KEY_FILE`, комментарий к `IMAGE_TAG`;
  `deploy/docker-compose.yml`: якорь `x-logging` у всех служб, образы
  `crm-portal:${IMAGE_TAG:-local}` и `crm-portal-nginx:${IMAGE_TAG:-local}`,
  том `backup-status` в `web`/`web-heavy` только для чтения (дампа
  `backups` в `web` нет), healthcheck `scheduler`/`notify-poller`/`backup`;
  `settings.py`: разбор `HEALTH_ALLOWED_IPS` —
  `backend/tests/test_ops_deploy.py`
  (`test_env_example_has_health_and_backup_vars`, `test_compose_has_logging_limits_for_every_service`, `test_images_use_image_tag`, `test_backup_status_volume_is_not_backups`, `test_scheduler_and_poller_have_healthchecks`)
  — (FR-1226, FR-1228, FR-1239, FR-1240).
- [x] T-37002 [code] `backend/tests/test_ops_deploy.py`: каркас только для
  проверок этапа 1 (RED); проверки следующих этапов добавляются вместе с
  задачами своего этапа, чтобы дерево не оставалось красным между этапами —
  тот же файл — (FR-1226, FR-1228, FR-1239, FR-1240).
- [x] T-37003 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-037-stage1.md` — (FR-1224, FR-1239, FR-1240).

## Этап 2 — наблюдение и heartbeat

- [x] T-37004 [code] `backend/tests/test_ops_health.py`: allowlist
  (свой/чужой адрес, подделка `X-Forwarded-For` с недоверенного адреса),
  404 при пустом списке, 200 при норме, 503 при отказе каждой проверки,
  отсутствие секретов и адресов служб, `no-store` — (RED) —
  (FR-1224…FR-1227).
- [x] T-37005 [code] `backend/apps/core/services/health.py`, `health_deep`
  в `views/pages.py`, маршрут в `urls.py`: проверки БД, Valkey, очередей,
  heartbeat, маркеров, JSON, таймауты — `test_ops_health.py` (GREEN) —
  (FR-1224…FR-1227, FR-1229).
- [x] T-37006 [code] `platform_heartbeat` в `apps/core/tasks.py` (пишет
  только ключ `scheduler`), cron 47 → 48, обновление
  `crm:heartbeat:notify_poller` в `notify_poll`;
  `backend/tests/test_ops_heartbeat.py`
  (`test_platform_heartbeat_writes_only_scheduler_key`,
  `test_notify_poll_updates_own_heartbeat`) — (FR-1228).
- [x] T-37007 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-037-stage2.md` — (FR-1224…FR-1229).

## Этап 3 — копии

- [x] T-37008 [code] `deploy/backup/backup.sh`: sha256 и атомарный
  `last-backup.json` в томе `backup-status`, успех только при трёх
  файлах — `test_ops_deploy.py`
  (`test_backup_writes_checksums_and_marker`, `test_backup_keeps_14_days`)
  — (FR-1230, FR-1231).
- [x] T-37009 [code] `deploy/backup/verify.sh` и строка crontab
  `0 3 * * 0`: `pg_restore --list`, `tar -tzf`, `last-verify.json` в
  `backup-status` — `test_ops_deploy.py`
  (`test_verify_script_checks_dump_and_archives`,
  `test_crontab_has_weekly_verify`) — (FR-1235, NFR-882).
- [x] T-37010 [code] `deploy/backup/export.sh`, `deploy/backup/Dockerfile`
  (`postgres:17-alpine` + `age`), сборка службы `backup` в compose:
  проверка sha256, шифрование, атомарная запись, маркер, ротация 90 дней с
  сохранением последней успешной копии, отказ без ключа —
  `test_ops_deploy.py`
  (`test_export_requires_age_key`, `test_export_retention_90_days`,
  `test_export_keeps_latest_copy`, `test_backup_service_builds_custom_image`)
  — (FR-1232…FR-1234).
- [x] T-37011 [code] Прогон на стенде с временным ключом: ночная копия,
  `verify.sh`, `export.sh` в `crm-work/slice037/export-check/`; проверить
  маркеры и расшифровку — `crm-work/slice037/backup-check.log` —
  (FR-1230…FR-1237).
- [x] T-37012 [review] Независимое ревью этапа 3 —
  `docs/reviews/CODE-037-stage3.md` — (FR-1230…FR-1237).

## Этап 4 — журналы

- [x] T-37013 [code] `JsonFormatter` в `config/log_format.py` и `LOGGING`,
  `escape=json` в `deploy/nginx.conf` и `deploy/nginx.prod.conf` с `$uri`
  и без запрещённых переменных; `backend/tests/test_ops_logs.py` —
  (FR-1238, FR-1239).
- [x] T-37014 [review] Независимое ревью этапа 4 —
  `docs/reviews/CODE-037-stage4.md` — (FR-1238, FR-1239).

## Этап 5 — выпуск и откат

- [x] T-37015 [code] `deploy/release.sh`, `deploy/rollback.sh`,
  `docs/ops/releases.md`, `docs/ops/incidents.md` — `test_ops_deploy.py`
  (`test_release_runs_migrate_before_services`, `test_release_restarts_nginx_and_records`,
  `test_rollback_uses_given_tag_and_records`) — (FR-1240…FR-1242).
- [x] T-37016 [code] Прогон на стенде двумя тегами: выпуск, отказ
  health-gate, откат; запись в журнале — `crm-work/slice037/release.log` —
  (FR-1240…FR-1242, NFR-885).
- [x] T-37017 [review] Независимое ревью этапа 5 —
  `docs/reviews/CODE-037-stage5.md` — (FR-1240…FR-1242).

## Этап 6 — документы и приёмка

- [x] T-37018 [code] `docs/ops/runbook.md`: команды выпуска/отката,
  соответствие алертов проверкам, работа с ключом `age`;
  `deploy/RESTORE.md`: вывезенные копии и восстановление из
  зашифрованной копии — (FR-1237, FR-1243).
- [x] T-37019 [code] Финальная проверка: `sdd.py проверить`, тесты
  инструментов, полный pytest на PostgreSQL, дымовой Playwright (вход,
  список заявок, `/health/`), отчёт
  `specs/037-operations/acceptance.md` — (все FR, NFR-881…NFR-886).
- [x] T-37020 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-037.md` — (SPEC-037).