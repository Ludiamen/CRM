---
id: REV-CODE-030-stage3
вид: отчёт
статус: черновик
версия: 1
проверяет: CODE-030-stage3
исполнитель: alibaba-token-plan/qwen3.7-plus
дата: 2026-12-06
---

# Ревью этапа 3 среза 030 (коммиты cc0141c, 589c07b)

## Вердикт

**Этап 3 выдерживает ревью. Переход к приёмке разрешён.** Блокирующих замечаний нет. Стендовая команда, E2E тесты, правка `_moment` и скрипт запуска реализованы корректно. E2E покрывает основные пользовательские сценарии (пресет и доставка, своё время и ошибка, отмена, 360px). FR-1143 (удаление/потеря доступа) покрыт unit-тестами, что допустимо.

## Таблица находок

| № | Тип | Файл:строка | Суть | Рекомендация | Статус |
|---|---|---|---|---|---|
| 1 | ок | `e2e_reminder_due.py:21` | `require_stand()` вызывается первым (до чтения базы). | — | ✓ |
| 2 | ок | `e2e_reminder_due.py:23-25` | Сдвигает только ожидающие (`state=PENDING`). | — | ✓ |
| 3 | ок | `e2e_reminder_due.py:26` | Запускает обход `reminders.run(now)`. | — | ✓ |
| 4 | ок | `e2e_reminder_due.py:27` | Вывод — одна строка `reminder_due: shifted=<N> notified=<N>`. | — | ✓ |
| 5 | ок | `e2e_reminder_due.py` | Нет секретов/ПДн. | — | ✓ |
| 6 | ок | `test_t30_reminder.py:13-14` | Уникальные имена через `_tag()` (uuid). | — | ✓ |
| 7 | ок | `test_t30_reminder.py:8` | Использует `helpers_messenger`, `helpers_sd` (не `tests.support*`). | — | ✓ |
| 8 | ок | `test_t30_reminder.py:39-54` | `test_t30_reminder_preset_delivered`: пресет ставит напоминание, обход доставляет, уведомление видно в портале. | — | ✓ |
| 9 | ок | `test_t30_reminder.py:57-72` | `test_t30_custom_error_and_cancel`: прошлое время даёт ошибку, ожидающее напоминание отменяется. | — | ✓ |
| 10 | ок | `test_t30_reminder.py:75-81` | `test_t30_mobile_360`: форма не даёт горизонтальной прокрутки на 360px. | — | ✓ |
| 11 | ок | `test_t30_reminder.py` | Надёжные локаторы: `data-reminder-pending`, `data-error="remind_at"`, `data-notification`, роли (`get_by_role`). | — | ✓ |
| 12 | ок | `test_t30_reminder.py` | Нет зависимости от порядка тестов (каждый тест создаёт свой диалог). | — | ✓ |
| 13 | ок | `test_t30_reminder.py` | Нет ложных зелёных (проверяют конкретные элементы). | — | ✓ |
| 14 | ок | `views/reminders.py:24-35` | `_moment`: проверка `preset == "custom"` корректна; если preset != "custom", то `remind_custom` игнорируется. | — | ✓ |
| 15 | ок | `views/reminders.py:27-34` | Если `preset == "custom"`, то проверяется `remind_custom`: пустое → ошибка, неверный формат → ошибка. | — | ✓ |
| 16 | ок | `test_messenger_reminder_pages.py:58-81` | Тест `test_custom_time_and_errors_keep_value` покрывает правку `_moment`. | — | ✓ |
| 17 | ок | `run-t30.sh` | Скрипт запуска E2E: замок `test.lock`, загрузка `.env`, сбор тестов, фильтр по браузеру, запуск pytest. | — | ✓ |
| 18 | ок | `run-t30.sh:19` | Фильтр `test_t30_.*\[$BROWSER\]$` — только тесты среза 030. | — | ✓ |
| 19 | неточно | `test_t30_reminder.py` | FR-1143 (удаление/потеря доступа) не покрыт E2E. | Не блокирует: FR-1143 покрыт unit-тестами (`test_cancel_and_delete_cancel_pending`, `test_run_cancels_deleted_message_and_lost_member`). E2E фокусируется на пользовательских сценариях. | Замечание без блокировки |
| 20 | ок | `test_kb_boundaries.py:282` (коммит 589c07b) | Счётчик обновлён: 62 → 63 (добавился вид напоминания). | — | ✓ |

## Проверка первичного кода

| Файл | Строка | Факт | Соответствие SPEC-030 |
|---|---|---|---|
| `e2e_reminder_due.py` | 14 | `from apps.messenger.stand import require_stand` | Точка защиты стенда ✓ |
| `e2e_reminder_due.py` | 21 | `require_stand()` первым | Защита до чтения базы ✓ |
| `e2e_reminder_due.py` | 23-25 | `filter(state=PENDING).update(remind_at=...)` | Сдвиг только ожидающих ✓ |
| `e2e_reminder_due.py` | 26 | `reminders.run(now)` | Запуск обхода ✓ |
| `e2e_reminder_due.py` | 27 | `self.stdout.write(...)` | Вывод одной строки ✓ |
| `test_t30_reminder.py` | 13-14 | `uuid.uuid4().hex[:8]` | Уникальные имена ✓ |
| `test_t30_reminder.py` | 8 | `from tests.e2e import helpers_messenger, helpers_sd` | Использование helpers ✓ |
| `test_t30_reminder.py` | 47 | `helpers_sd._stand_command("e2e_reminder_due")` | Вызов стендовой команды ✓ |
| `test_t30_reminder.py` | 48 | `re.fullmatch(r"reminder_due: shifted=\d+ notified=[1-9]\d*", line)` | Проверка вывода ✓ |
| `test_t30_reminder.py` | 62 | `form.locator('input[name="remind_custom"]').fill("2020-01-01T10:00")` | Своё время (прошлое) ✓ |
| `test_t30_reminder.py` | 64 | `expect(...).to_contain_text("должно быть в будущем")` | Проверка ошибки ✓ |
| `test_t30_reminder.py` | 71 | `get_by_role("button", name="Отменить напоминание").first.click()` | Отмена ✓ |
| `test_t30_reminder.py` | 78 | `bob_page.set_viewport_size({"width": 360, "height": 800})` | 360px ✓ |
| `test_t30_reminder.py` | 80 | `bob_page.evaluate("document.documentElement.scrollWidth") <= 360` | Проверка прокрутки ✓ |
| `views/reminders.py` | 26 | `preset = request.POST.get("preset") or "20m"` | Пресет по умолчанию ✓ |
| `views/reminders.py` | 27 | `if preset == "custom":` | Проверка своего времени ✓ |
| `views/reminders.py` | 28-30 | Проверка `remind_custom`: пустое → ошибка | Защита от пустого ✓ |
| `views/reminders.py` | 31-34 | `datetime.fromisoformat(custom)` с обработкой `ValueError` | Парсинг даты ✓ |
| `views/reminders.py` | 35 | `return reminders.preset_moment(preset, timezone.now())` | Пресет ✓ |
| `run-t30.sh` | 6 | `LOCK=$CRM/crm-work/slice030/test.lock` | Замок ✓ |
| `run-t30.sh` | 11 | `exec 9>"$LOCK"; flock -n 9` | Блокировка ✓ |
| `run-t30.sh` | 19 | `grep -E "^tests/e2e/test_t30_.*\[$BROWSER\]$"` | Фильтр по срезу и браузеру ✓ |
| `test_kb_boundaries.py` | 282 | `assert len(rest) == 63` | Счётчик обновлён ✓ |

## Проверка соответствия SPEC-030

| Требование | Реализация | Тесты | Статус |
|---|---|---|---|
| FR-1138 (меню, доступ) | E2E: открытие формы, пресет | `test_t30_reminder_preset_delivered` | ✓ |
| FR-1139 (пресеты, своё время, ошибки) | E2E: пресет, своё время (прошлое) → ошибка | `test_t30_reminder_preset_delivered`, `test_t30_custom_error_and_cancel` | ✓ |
| FR-1140 (замена, отмена) | E2E: отмена | `test_t30_custom_error_and_cancel` | ✓ |
| FR-1141 (вид, доставка) | E2E: уведомление в портале | `test_t30_reminder_preset_delivered` | ✓ |
| FR-1142 (обход) | E2E: стендовая команда запускает обход | `test_t30_reminder_preset_delivered` | ✓ |
| FR-1143 (удаление, потеря доступа) | Unit-тесты (не E2E) | `test_cancel_and_delete_cancel_pending`, `test_run_cancels_deleted_message_and_lost_member` | ✓ (unit) |
| FR-1146 (тесты) | E2E + unit + полный прогон | Все тесты | ✓ |
| FR-1147 (доступность, 360px) | E2E: 360px | `test_t30_mobile_360` | ✓ |

## Проверка качества

| Аспект | Проверка | Статус |
|---|---|---|
| Стендовая команда | `require_stand()` первым, сдвиг только ожидающих, запуск обхода, одна строка вывода | ✓ |
| E2E сценарии | Пресет и доставка, своё время и ошибка, отмена, 360px | ✓ |
| Уникальные имена | `_tag()` через uuid | ✓ |
| Helpers | `helpers_messenger`, `helpers_sd` (не `tests.support*`) | ✓ |
| Локаторы | `data-` атрибуты, роли | ✓ |
| Нет зависимости от порядка | Каждый тест создаёт свой диалог | ✓ |
| Нет ложных зелёных | Проверяют конкретные элементы | ✓ |
| Правка `_moment` | Проверка `preset == "custom"`, игнорирование `remind_custom` для пресетов | ✓ |
| Скрипт запуска | Замок, фильтр по браузеру, запуск pytest | ✓ |
| FR-1143 | Покрыт unit-тестами (не E2E) | ✓ (допустимо) |

## Проверка регрессий

- Правка `_moment` в `views/reminders.py` решает проблему: если пользователь выбрал пресет, но в поле `remind_custom` осталось старое значение, оно не будет использовано.
- Тест `test_custom_time_and_errors_keep_value` покрывает правку.
- **Регрессий нет.**

## Итог

Этап 3 среза 030 реализован корректно. Стендовая команда, E2E тесты, правка `_moment` и скрипт запуска работают правильно. E2E покрывает основные пользовательские сценарии. FR-1143 (удаление/потеря доступа) покрыт unit-тестами, что допустимо.

**Переход к приёмке разрешён.**
