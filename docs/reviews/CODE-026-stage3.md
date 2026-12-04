---
id: REV-CODE-026-stage3
вид: отчёт
статус: черновик
версия: 3
проверяет: TASKS-026 sha256:c7e763ad2025dee3094ff3ec3ec706ecf12e33d2ddc6f2bfd9ee64654
исполнитель: alibaba-token-plan/qwen3.7-max
дата: 2026-12-04
---

# Круг 3 — фокусная проверка R7

Автор — DeepSeek Flash; проверяющий — **alibaba-token-plan/qwen3.7-max** (Alibaba Qwen).
Проверено только исправление R7 из круга 2: `robust=True` и тест отказа уведомления.

**Вердикт: годен.**

## R7 → статус

| Находка | Статус | Основание |
|---|---|---|
| R7 — on_commit падает после commit | **закрыта** | `backend/apps/org/services/reports.py:98,107`: оба `transaction.on_commit(send, robust=True)`. Django 5.2: `robust=True` ловит исключения callback, логирует их, не пробрасывает наружу. `test_report_notify.py:213–226`: `monkeypatch.setattr(notify_dispatch, "create_once", boom)` → `_create` возвращает `report` с `pk`, уведомление не создано. Тест проходит с `django_capture_on_commit_callbacks(execute=True)` — callbacks выполняются, исключение не выходит. Побочных дефектов нет: `robust=True` не меняет семантику успешного пути, только изолирует ошибки |

## Выполненные проверки

- Прочитаны `backend/apps/org/services/reports.py:91–107` и `backend/tests/test_report_notify.py:213–226`.
- Статически подтверждено: `robust=True` у обоих on_commit; тест заменяет `create_once` на RuntimeError, проверяет сохранность отчёта и отсутствие уведомления.
- **26 passed** — результат автора, сообщённый владельцем, не независимый прогон этого круга.

Создан только этот отчёт. Код, тесты, задачи, план, спецификация, HANDOFF и чужие
изменения не менялись; коммит, подпись, push и операции со стендом не выполнялись.

---

# Архив круга 2 — не текущий вердикт

Автор — DeepSeek Flash; проверяющий — **alibaba-token-plan/qwen3.7-max**.

**Вердикт круга 2: годен.**

R1–R6 закрыты. Добавлена R7 (важная, не блокирующая).

## R1–R6 → статус

| Находка | Статус | Основание |
|---|---|---|
| R1 — путь создания уведомлений | **закрыта** | `notify_kinds.py:183–202`: `events=()` у всех трёх report-видов. `reports.py:91–107`: `_notify_submitted`/`_notify_confirmed` вызывают `notify_dispatch.create_once` через `transaction.on_commit`. `tasks.py:102`: `report_reminders` вызывает `create_once` напрямую. Доменные `events.publish` сохранены. Таблица `test_notify_catalog.py:142–147` ожидает `()` |
| R2 — актуальность и object_ref | **закрыта** | `_report_parts`:102–118 — строгая валидация (префикс, длина, суффикс, PK>0, version≥1, ISO-дата, понедельник). `_report_still_relevant`:121–150 — submitted (версия+can_view), confirmed (автор+state+can_view), due (user_id+is_due). `test_due_stale_and_foreign_refs`:163–176 проверяет stale/повреждённые/чужие ссылки |
| R3 — версии очистки и гонка | **закрыта** | `_chunks`:110–117 возвращает (pk, version). `_clear_chunk`:120–140 и `_delete_chunk`:143–159 — под `select_for_update` сравнивают `row.version != expected`. `test_purge_stale_candidate_skips`:192–212 доказывает корректность CAS |
| R4 — атомарность аудита очистки | **закрыта** | `_clear_chunk`:125–139 и `_delete_chunk`:148–158 — изменения и `audit.record` в одной `transaction.atomic()`. `test_audit_failure_rolls_back_chunk`:121–136 подтверждает откат |
| R5 — 65 уникальных кодов | **закрыта** | `test_messenger_notify_2.py:249–250`: `len(catalog)==65` и `len({code})==65` |
| R6 — доказательность новых проверок | **закрыта** | `test_after_submit_no_reminder`:136–148, `test_tuesday_catchup`:151–160, `test_short_month_actual_cleanup`:139–150, `test_settings_reduction_applies_next_run`:153–161, `test_cron_registration_parameters`:164–170, `test_due_query_budget`:179–193 |

## Новая находка R7

| № | Важность | Файл и строка | Дефект и поправка |
|---|---|---|---|
| R7 | **Важная** | `reports.py:91–107` | `transaction.on_commit(send)` с `robust=False`. Если `create_once` выбросит исключение после COMMIT, пользователь увидит ошибку 500. **Поправка:** `robust=True` с логированием или try/except в `send()` |

---

# Архив круга 1 — не текущий вердикт

Автор — DeepSeek Flash; проверяющий — **openai/gpt-6.1-sol**.

**Вердикт круга 1: вернуть на доработку.**

0 блокирующих / 6 важных / 0 низких находок (R1–R6).

## Таблица находок круга 1

| № | Важность | Файл и строка | Находка |
|---|---|---|---|
| R1 | **Важная** | `notify_kinds.py:172–189` | Вместо прямого `create_once` используется автоподписка |
| R2 | **Важная** | `notify_kinds.py:100–137` | Submitted не проверяет версию; due игнорирует employee_id |
| R3 | **Важная** | `tasks.py:114–126` | Очистка не сравнивает ожидаемую версию кандидата |
| R4 | **Важная** | `tasks.py:116–141` | Аудит после коммита строк |
| R5 | **Важная** | `test_messenger_notify_2.py:249–250` | 65 видов и 62 уникальных кода |
| R6 | **Важная** | `test_report_notify.py:62–117` | Часть проверок не доказывает свойство |
