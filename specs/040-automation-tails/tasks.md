---
id: TASKS-040
вид: задачи
статус: утверждён
версия: 1
зависит_от: PLAN-040
основан_на: PLAN-040 sha256:1ce96b29799342e1aab9bab2497b50b5a22a4508cfabe08eeb35de1aa7a4ed6e
подпись: Максим | 2026-12-21T22:07+03:00 | sha256:f8d8cf268d028b5b7e9e5733e2d3f068846b634682f2cadce2a717a9108cf4c3
---

# Задачи среза 040

Этапы идут последовательно; следующий не начинается, пока предыдущий не закрыт
независимым ревью. Внутри этапа — RED → GREEN. Общий файл — один автор за раз:
`services/rules.py` — T-40002 и T-40007 (этап 3, только если нужен); `apps.py` —
T-40002; `tests/test_automation_dismissal.py` — T-40001/T-40002;
`tests/load/benchmark_automation.py` — T-40004; `crm-work/slice040/run-load.sh`
— T-40005. Тесты с общей базой — под `crm-work/slice040/test.lock`; долгие —
`systemd-run --user`; стенд не сбрасывать. Секреты в отчётах — `***`.

## Этап 1 — увольнение автора правил

- [x] T-40001 [code] RED: включённое правило автора с отложенным действием
  выключается, действие `skipped`, аудит `automation.rule_disabled` без автора;
  уже выключенное правило не даёт записи; чужое правило не меняется; повторное
  событие идемпотентно; отложенные строки ранее выключенного правила дозревают
  `skipped` через `tick.run_due`; аудит и лог без ПДн и секретов —
  `backend/tests/test_automation_dismissal.py` — (FR-1268, FR-1269, FR-1270,
  NFR-897).
- [x] T-40002 [code] `rules.on_user_dismissed(user_id)`: выключение правил
  автора, `tick.cancel_rule`, аудит без автора; подписка в `apps.py` рядом с
  роботами; без импорта `org` — `backend/apps/automation/services/rules.py`,
  `backend/apps/automation/apps.py` — (FR-1268…1270).
- [ ] T-40003 [review] Независимое ревью этапа 1 —
  `docs/reviews/CODE-040-stage1.md` — (FR-1268…1270).

## Этап 2 — замер NFR-889

- [ ] T-40004 [code] `benchmark_automation.py`: 200 роботов стадии `waiting` +
  200 правил `task_status_changed` с условием `status = waiting`; 30 прогревов,
  100 событий `dispatch.dispatch`; p95 = `times[int(0.95*n)-1]`, median, max,
  top; удаление созданных строк; запуск через `standtools`; источник — первая
  активная задача и первый активный сотрудник, иначе явный выход, как в
  `benchmark_rules.py` — `backend/tests/load/benchmark_automation.py` —
  (FR-1271, NFR-895, NFR-896).
- [ ] T-40005 [arch] `run-load.sh`: запуск под
  `crm-work/slice040/test.lock`, `load.log`/`load.status`/`load.exit`, без
  сброса стенда; базовый замер и артефакт — `crm-work/slice040/` —
  (FR-1271, NFR-896).
- [ ] T-40006 [review] Независимое ревью этапа 2 (методика, артефакт) —
  `docs/reviews/CODE-040-stage2.md` — (FR-1271, NFR-895/896).

## Этап 3 — оптимизация по факту

- [ ] T-40007 [code] **Только если базовый p95 > 100 мс:** убрать лишние
  `select_related`/`prefetch_related`, тянуть действия только для
  прошедших условия/стадию, пакетная запись пропусков; при необходимости —
  аддитивный индекс (миграция `automation 0003`). Поведение не меняется —
  `backend/apps/automation/services/{rules.py,stage_robots.py}`, при индексе —
  `models.py`/`migrations/0003` — (FR-1272, FR-1273).
- [ ] T-40008 [arch] Повторный замер после правок; если p95 всё ещё > 100 —
  остановка, факты владельцу, NFR не меняется — `crm-work/slice040/load.log`,
  `crm-work/slice040/facts.md` — (FR-1272, FR-1273, NFR-895).
- [ ] T-40009 [review] Независимое ревью этапа 3 (или запись «не требовалась»)
  — `docs/reviews/CODE-040-stage3.md` — (FR-1272, FR-1273).

## Этап 4 — приёмка

- [ ] T-40010 [arch] Полный серверный прогон `systemd-run --user`, ворота,
  тесты чисел и меню — `crm-work/slice040/full.*` — (FR-1274, FR-1275).
- [ ] T-40011 [code] Отчёт приёмки — `specs/040-automation-tails/acceptance.md`
  — (все FR/NFR).
- [ ] T-40012 [review] Независимое ревью приёмки —
  `docs/reviews/ACCEPT-040.md` — (все).

## Точные числа и границы

- Числа: права **37**, cron **49**, `POINTS` **35**, меню **37**, уведомления
  **66**, `StoredFile` **11**; миграций нет, если замер не потребует индекса.
- Не входят: новые возможности карты, webhook, робот стадии для заявок,
  изменение NFR-889 без решения владельца.
- Сброс стенда — только по решению владельца; секреты в отчётах — `***`.