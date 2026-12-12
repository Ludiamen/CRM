---
id: TASKS-038
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-038
основан_на: PLAN-038 sha256:d21ec4b1df50d25590cdae1fb058ae09ee8626f0d6416e9c46184a1e837753f1
подпись: Максим | 2026-12-12T17:06+03:00 | sha256:028d2497e0a5ebd1ebbfc1faad8960abfecec3b5f68354a329f59df53d8148eb
---

# Задачи среза 038

Этапы идут последовательно; следующий этап не начинается, пока предыдущий не
закрыт независимым ревью. Внутри этапа сначала падающие тесты (RED), затем
реализация до зелёного (GREEN). Общие файлы
`backend/apps/core/services/health.py`, `backend/apps/core/views/pages.py`,
`deploy/release.sh` — один автор за раз. Прогоны с общей базой — под замком
`crm-work/slice038/test.lock`, только после завершения чужого прогона 036;
долгие — `systemd-run --user`. Стенд не сбрасывается; секреты в отчётах —
`***`.

## Этап 1 — контракт `/health/deep/?scope=core`

- [x] T-38001 [code] `backend/tests/test_ops_health.py` (RED): `scope=core`
  даёт ровно шесть ключей `checks` (`db`, `valkey`, `queues`, `workers`,
  `scheduler`, `notify_poller`); 200 при шести истинных и 503 при одной
  ложной; запрос без параметра — десять ключей; `scope=full` и мусор — 400;
  чужой адрес с `scope=core` — 404; `Cache-Control: no-store` на 200, 400,
  503; в ответе нет секретов и адресов служб —
  `backend/tests/test_ops_health.py`
  (`test_scope_core_has_six_checks`, `test_scope_full_is_rejected`,
  `test_scope_unknown_is_400`, `test_scope_core_disallowed_is_404`,
  `test_scope_core_no_store`) — (FR-1244, NFR-887, NFR-888).
- [x] T-38002 [code] `backend/apps/core/services/health.py`: `CORE_CHECKS` из
  шести имён, `deep_report(scope="full")` собирает `checks` по выбранному
  набору, метрики как раньше, неизвестный `scope` — `ValueError`;
  `backend/apps/core/views/pages.py`: allowlist первым, разбор `scope`,
  `400` для иного значения, `no-store` на всех ответах — GREEN к T-38001 —
  (`backend/apps/core/services/health.py:241-276`,
  `backend/apps/core/views/pages.py:47-54`) — (FR-1244, NFR-887).
- [x] T-38003 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-038-stage1.md` — (FR-1244, NFR-887, NFR-888).

## Этап 2 — гейт выпуска и проверяемый журнал

- [x] T-38004 [code] `backend/tests/test_ops_deploy.py` (RED): `.env.example`
  содержит `HEALTH_ALLOWED_IPS=127.0.0.1,172.31.77.0/24` и пример
  `RELEASE_HEALTH_URL`; скрипты содержат `RELEASE_HEALTH_URL`, дедлайн 60 с,
  проверку кода 200 и `RELEASES_JOURNAL`; тест исполняет `release.sh` и
  `rollback.sh` с подставными `docker`/`curl` в `PATH` и временным журналом:
  строка успеха, строка отказа при коде 503 и код возврата 1; `sh -n`
  сохраняется — `backend/tests/test_ops_deploy.py`
  (`test_env_example_has_release_gate`,
  `test_release_uses_release_health_url_and_deadline`,
  `test_release_and_rollback_write_journal`) — (FR-1245, FR-1246, FR-1247,
  NFR-887, NFR-888).
- [x] T-38005 [code] `deploy/release.sh`, `deploy/rollback.sh`: гейт по
  `RELEASE_HEALTH_URL` (`200` — успех; `503`, `400`, `000`, таймаут — отказ),
  дедлайн 60 с с паузой 2 с и `--max-time 5`; журнал
  `JOURNAL=${RELEASES_JOURNAL:-../docs/ops/releases.md}`; строка пишется до
  выхода с кодом 1; `deploy/.env.example`: сеть compose в allowlist,
  `RELEASE_HEALTH_URL` с комментарием, `NGINX_HEALTH_URL` — только
  healthcheck nginx — GREEN к T-38004 — (`deploy/release.sh:9-38`,
  `deploy/rollback.sh:13-43`, `deploy/.env.example:88-96`) — (FR-1245,
  FR-1246, NFR-887, NFR-888).
- [x] T-38006 [review] Независимое ревью этапа 2 —
  `docs/reviews/CODE-038-stage2.md` — (FR-1245…FR-1247, NFR-887, NFR-888).

## Этап 3 — документы и живой прогон

- [x] T-38007 [code] `docs/ops/runbook.md`: команды выпуска/отката с
  `RELEASE_HEALTH_URL`, разница полного и ядерного набора, требование к
  `HEALTH_ALLOWED_IPS` (сеть источника гейта, обычно `CRM_SUBNET`), порядок
  при отказе гейта — (FR-1249).
- [x] T-38008 [code] Живой прогон на свободном стенде (после завершения 036,
  под `crm-work/slice038/test.lock`): здоровый выпуск, остановка Valkey,
  `503` и `checks.valkey=false`, отказ `release.sh` с кодом 1, строка в
  временном журнале, возврат Valkey, `200`; артефакты
  `crm-work/slice038/release.log`, `journal-sample.md`, `deep-fail.json`,
  `source-address.txt` (фактический адрес источника) — (FR-1248, NFR-887).
- [x] T-38009 [review] Независимое ревью этапа 3 (runbook и артефакты) —
  `docs/reviews/CODE-038-stage3.md` — (FR-1248, FR-1249).

## Этап 4 — приёмка

- [ ] T-38010 [code] Финальная проверка: `sdd.py проверить`, тесты
  инструментов, полный pytest на PostgreSQL под замком, дымовой проход
  `/health/` и `/health/deep/?scope=core`, отчёт
  `specs/038-ops-tail/acceptance.md` — (все FR, NFR-887…888).
- [ ] T-38011 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-038.md` — (SPEC-038).