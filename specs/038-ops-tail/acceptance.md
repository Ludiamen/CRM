---
id: ACCEPT-038
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-038, PLAN-038, TASKS-038
---

# Приёмка среза 038: хвосты эксплуатации 037

Срез предъявлен к приёмке. Решение владельца фиксируется после ревью
`ACCEPT-038`.

Срез закрывает четыре разрыва приёмки 037: слепой гейт выпуска, непрогнанный
живой отказ, недоказанная запись журнала выкладок и расхождение контракта
`/health/deep/` с подписанным планом 037.

## Что сделано

- **Ядерный набор проверок.** `backend/apps/core/services/health.py`:
  `CORE_CHECKS` — шесть проверок (`db`, `valkey`, `queues`, `workers`,
  `scheduler`, `notify_poller`); `deep_report(scope)` отдаёт `full` (десять
  проверок, поведение 037) или `core`; неизвестный `scope` — `ValueError`.
  `backend/apps/core/views/pages.py`: allowlist проверяется первым, затем
  `scope`; `core` — 200/503, иное — 400 без подробностей; `no-store` на всех
  ответах.
- **Гейт выпуска и отката.** `deploy/release.sh`, `deploy/rollback.sh`
  проверяют `RELEASE_HEALTH_URL` (по умолчанию
  `http://127.0.0.1:8031/health/deep/?scope=core`) по HTTP-коду `200`;
  `503`, `400`, `000` и таймаут — код 1 и строка в журнале; дедлайн 60 с
  (`RELEASE_GATE_SECONDS`), пауза 2 с, запрос ≤5 с, редирект 301→https
  проходится (`-ksL`). `NGINX_HEALTH_URL` остаётся только у healthcheck
  контейнера nginx.
- **Проверяемый журнал.** `RELEASES_JOURNAL` переопределяет путь (по умолчанию
  `../docs/ops/releases.md`); формат строки не изменился. Тест исполняет оба
  скрипта с подставными `docker`/`curl` и временным журналом, проверяет строки
  успеха, отказа и код возврата.
- **Документы.** `docs/ops/runbook.md`: команды через `RELEASE_HEALTH_URL`,
  ядерный и полный набор, требование сети `CRM_SUBNET` в
  `HEALTH_ALLOWED_IPS`, порядок при отказе гейта. `deploy/.env.example`:
  `HEALTH_ALLOWED_IPS=127.0.0.1,172.31.77.0/24`, примеры
  `RELEASE_HEALTH_URL` и `RELEASES_JOURNAL`.

## Точные числа

Не меняются: права **37**, cron **48**, `POINTS` **35**, меню администратора
**37**, уведомления **66**, назначения `StoredFile` **11**, миграций нет,
новых Python-зависимостей нет.

## Проверки на стенде

Живой прогон 2026-12-12, артефакты — `crm-work/slice038/`.

| Что | Результат |
|---|---|
| `/health/deep/?scope=core` при норме | 200, ровно шесть ключей, все `true` (`deep-ok.txt`) |
| Адрес источника гейта | `remote_addr=172.31.77.1`, входит в `172.31.77.0/24` (`source-address.txt`) |
| Valkey остановлена | 503, `checks.valkey=false`, набор шесть ключей (`deep-fail.json`) |
| `release.sh` при отказе ядра | код 1, строка «выпуск — health-gate не прошёл» в тестовом журнале (`release.log`, `journal-sample.md`) |
| Valkey возвращена | 200, все шесть `true` (`deep-restored.txt`) |
| `rollback.sh local` | код 0, строка «откат — здоров» (`rollback.log`) |
| Боевой журнал | `docs/ops/releases.md` не изменён |

## Тесты

- `backend/tests/test_ops_health.py`, `test_ops_deploy.py` — **50 passed**
  (`crm-work/slice038/stage2-tests.log`).
- `python3 -m unittest discover -s tools -p "test_*.py"` — **176 OK**.
- `python3 tools/sdd.py проверить` — **0 ошибок** (одно прежнее
  предупреждение `CODE-025-stage1`, к срезу не относится).
- Полный серверный прогон: **6512 passed, 2 failed, 3 deselected**, 1:24:17
  (`crm-work/slice038/full.log`). Падения не связаны с 038 и разобраны:
  - `test_task_from_agenda_is_idempotent` — жёсткая дата `2026-12-10` стала
    прошлым (дата-зависимая хрупкость, как в 036/037); тест переведён на
    `moscow_today() + 7 дней`;
  - `test_sd_boundaries.py` — ожидаемый список точек расширения не содержал
    `working_day` (добавлена срезом 037, тест 037 обновлён не был); добавлена.
  - Повторный прогон затронутых файлов — **25 passed**
    (`crm-work/slice038/rerun-affected.log`).

## Отклонения и ограничения

- **Живой отказ — Valkey, а не планировщик.** SPEC-038, сценарий 2,
  иллюстрирует отказ «остановлен планировщик»; живой прогон остановил Valkey.
  Причина: `release.sh` сам пересоздаёт `scheduler` перед гейтом, и отказ не
  удержался бы; Valkey входит в `CORE_CHECKS` и скриптом не пересоздаётся.
  Эквивалентность подтверждена ревью; логика `scheduler` покрыта
  view-тестами.
- **`CORE_CHECKS = CHECKS[:6]`** вместо явного перечисления шести имён:
  порядок закреплён тестом, который сверяет точные имена ключей.
- **`RELEASE_GATE_SECONDS`** — служебная переменная дедлайна гейта (по
  умолчанию 60); в PLAN/TASKS не перечислена, описана в runbook и
  `.env.example` не вынесена (значение по умолчанию подходит).
- **Полный прогон не полностью зелёный:** два падения выше исправлены после
  прогона; повторный прогон затронутых файлов зелёный. Полный прогон заново
  не запускался (1:24 ч) — как в приёмке 037.
- **`docs/ops/releases.md` не пополнялся** тестовыми строками: доказательство
  записи — временный журнал и артефакт.

## Трассировка

| Требование | Где закрыто |
|---|---|
| FR-1244 | `health.py`, `pages.py`, `test_ops_health.py` (8 тестов scope) |
| FR-1245 | `release.sh`, `rollback.sh`, `test_ops_deploy.py`, живой прогон |
| FR-1246 | `RELEASES_JOURNAL`, `test_release_and_rollback_write_journal` |
| FR-1247 | `test_release_and_rollback_write_journal`, `test_release_refuses_and_records_when_gate_fails` |
| FR-1248 | артефакты `crm-work/slice038/` |
| FR-1249 | `docs/ops/runbook.md`, `deploy/.env.example` |
| FR-1250 | SPEC-038, PLAN-038 |
| NFR-887 | дедлайн 60 с в скриптах, замер `curl` на стенде |
| NFR-888 | тесты ответа и журнала без секретов/ПДн |

## Отчёты ревью

- `docs/reviews/CODE-038-stage1.md` — годен;
- `docs/reviews/CODE-038-stage2.md` — годен (v2);
- `docs/reviews/CODE-038-stage3.md` — годен;
- `docs/reviews/ACCEPT-038.md` — после ревью приёмки.