---
id: REV-CODE-018-2
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-018-stage2 sha256:54e895d17ebc1ef3e2d09c9b36d6780656e1f2059b39ea2324572d02388232c2
исполнитель: deepseek/deepseek-v4-pro
дата: 2026-11-29
---

# Отчёт проверки кода среза 018, этап 2

Вердикт: «годен» (открытых находок — 0).

Модель-ревьюер — `deepseek/deepseek-v4-pro`. Проверены изменения этапа 2 (T-18005, T-18006) поверх базы
`140e2bb` (HEAD). Отпечаток в `проверяет` — sha256 конкатенации `git diff 140e2bb` (правка `services/errors.py`)
плюс полный текст двух новых файлов (`services/template_recurrence.py`,
`tests/test_task_template_recurrence.py`). Тесты с БД не запускались: их под общей блокировкой прогнал
оркестратор. Код и документы не менялись; записан только этот отчёт.

## Состав изменений

| Файл | Статус | Содержание |
|---|---|---|
| `backend/apps/tasks/services/template_recurrence.py` | новый | `Rule` (валидация) и чистые `next_due`/`latest_due` |
| `backend/apps/tasks/services/errors.py` | изменён | текст `template_rule_invalid` |
| `backend/tests/test_task_template_recurrence.py` | новый | шесть тестов арифметики и параметризованный тест валидации |

## Проверено и верно

- **Включительная конечная дата.** `_candidate` ограничивает день рамкой `start <= day <= end`, где
  `end = rule.last_ordinal` = `end_date` (если задан) или `date.max − deadline_days`. `test_inclusive_end_and_exclusive_cursor`
  подтверждает: `latest_due(…, now=позже)` возвращает `end_date`, `next_due(after=end_date)` — `None`, а
  `next_due(after=end_date 08:59)` — сам `end_date` (момент ещё не наступил).
- **Исключительный курсор.** `next_due` через `_bound(…, direction=1)` сдвигает день вперёд при
  `scheduled <= after`; `latest_due` в конце сверяет `result > after` по абсолютному моменту (UTC). Тот же тест
  показывает `latest_due(after=последний момент, …) is None`.
- **Интервальные недели от понедельника.** `_weekly` вычисляет `monday` начала недели
  (`start_date − (isoweekday−1)`), период `7×interval`, якорь цикла `anchor`, затем идёт по дням недели
  вверх/вниз. `test_first_day_and_monday_anchor`: `weekly(interval=2, weekdays=(1,5))` даёт 2027-01-08,
  затем 2027-01-18, `latest_due` — 2027-01-18.
- **Месяцы и високосность.** `_monthly` идёт по месяцам через линейный индекс и `monthrange`; месяцы без
  нужного числа пропускаются. `test_month_missing_day_and_leap_year`: `month_day=31` — январь→март (февраль
  пропущен), `interval=12, month_day=29` — 2028-02-29 (високосный).
- **Интервал и невозможные правила.** `__post_init__` запрещает `frequency=yearly`, пустые будни для
  `weekly`, `month_day>31`, `interval` вне 1–365, `end_date<start`, одновременные `end_date`+`max_runs`,
  `deadline_days>3650` (`test_rule_rejects_invalid_values`). Невозможное правило (февраль + `month_day=30`,
  `interval=12`) даёт `next_due is None` за ограниченное число шагов (`test_impossible_monthly_rule_is_bounded`).
- **Границы диапазона.** `__post_init__` проверяет `(end_date|start_date)+deadline_days ≤ date.max`;
  `last_ordinal` для открытого правила — `date.max − deadline_days`, чтобы срок последнего момента не вышел
  за `date.max`. `_monthly` сторожит `start <= month < 9999*12`.
- **Ограниченность работы.** `latest_due`/`next_due` не перебирают пропуски: `_daily` — O(1) (`elapsed // interval`),
  `_weekly` — O(≤7), `_monthly` — цикл не длиннее `4800/gcd(4800, interval)+1` (для `interval=12` — 401 шаг).
  `test_long_gap_returns_only_latest` доказывает O(1) на промежутке 2027→9621 год, без очереди за все пропуски.
- **Москва.** `_moment` собирает `datetime.combine(day, at, MOSCOW)`, сравнения моментов — по UTC
  (`astimezone(timezone.utc)`); `_bound` берёт день по `astimezone(MOSCOW)`. `test_moscow_date_roundtrip`
  (00:10 МСК, `now` в UTC) даёт правильный «переход через полночь».

## Находки

Открытых находок нет: высокая — 0, средняя — 0, низкая — 0. Арифметика дней/недель/месяцев сверена по
примерам тестов вручную; граничные случаи (конец включительно, курсор исключителен, отсутствующее число
месяца, високосный год, невозможное правило, длинный простой) совпадают с PLAN-018 (FR-956/957, NFR-762).

## Что не проверялось

- Тесты с БД (`test_task_template_recurrence`) не запускались — их прогнал оркестратор под общей блокировкой;
  здесь выполнена только статическая сверка по коду и примерам тестов.
- Интеграция `run_due`/`save_schedule`/`pause`/`resume` и привязка `config/cron.py` — этап 3; не выполнялись.
- Поведение интерфейса и e2e — этап 4; не выполнялись.

Путь отчёта: `docs/reviews/CODE-018-stage2.md`. Вердикт: **годен**. Открытых находок: 0.
