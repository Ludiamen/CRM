---
id: CODE-045-stage1
вид: отчёт
статус: черновик
версия: 1
дата: 2026-12-26
исполнитель: alibaba-token-plan/qwen3.8-flash
проверяет: HEAD b3f6eb05 (ветка slice/045-feedback; коммиты e52f566b…b3f6eb05)
---

# Ревью кода этапа 1 среза 045 «Обратная связь и развитие портала»

Проверяющий — `alibaba-token-plan/qwen3.8-flash` (семейство Qwen), не автор кода —
ревью независимо по правилу владельца 2026-11-28. Основания: утверждённые SPEC-045
(FR-1301…1313, NFR-907…910), PLAN-045, TASKS-045 (этап 1: T-45001…T-45004).
Ревью код-уровня: на этой машине нет Django/Docker, тесты не прогонялись; сверка —
по коду, дифам коммитов и артефактам `crm-work/slice045/`. Секретов в отчёте нет
(`***` при необходимости).

## Вердикт

**Блокеров нет — годен.** Модели, миграции, право, роли, меню и команда роли
соответствуют SPEC/PLAN; правки точных чисел существующих тестов корректны и не
ослабляют проверки. Замечания — уровня фиксации приёмки и мелкой правки.

## Таблица находок

| № | Где | Суть | Вердикт |
|---|-----|------|---------|
| 1 | `backend/apps/feedback/models.py:7-79`, `migrations/0001_initial.py` | Четыре модели по PLAN: `FeedbackItem` (kind/title≤200/text/status/release_label≤100/rank, `default_permissions=()`, check-ограничения `kind`/`status`, индексы `(status,release_label,rank,id)`, `(author,-created_at,-id)`, `(-created_at,-id)`); `FeedbackLink` (CASCADE, related `links`, order); `FeedbackAttachment` (OneToOne `core.StoredFile` PROTECT); `FeedbackSupport` (UniqueConstraint `item+user`). Миграция повторяет модель 1:1, только добавляющие операции, FK `core.User` → зависимость от `core 0028` ✓ | верно |
| 2 | `backend/apps/core/migrations/0028_feedback_permission.py:5-19` | Право `feedback.manage` через `get_or_create` + выдача только встроенной «Администратор портала»; обратная `unseed` удаляет право; паттерн идентичен принятому `0026_rooms_permission` (идемпотентность, отсутствие роли → пропуск, без падения) ✓; AlterField `purpose` с `("feedback","вложение обращения")` — порядок/длины совпадают с моделью `core/models/files.py:14-26`, `max_length=16` вмещает | верно |
| 3 | `backend/apps/polls/migrations/0003_polloption_feedback.py`, `backend/apps/polls/models.py:50-58` | `PollOption.feedback_item` — FK `feedback.FeedbackItem`, `null/blank`, `SET_NULL`, related `poll_options`, отдельный индекс; ссылки строковые — `polls` не импортирует `feedback` на уровне моделей (инвариант «модуль-приложение») ✓; данные старых опросов не трогаются | верно |
| 4 | `backend/config/settings.py:79`, `backend/config/urls.py:57-58`, `backend/apps/feedback/apps.py:9-17` | `apps.feedback` — последний в `INSTALLED_APPS` (после `apps.collabs`), URL подключён условно; `ready()` регистрирует `menu_items`, `audit_labels`, `notification_kinds`, `file_purposes` — как в PLAN | верно |
| 5 | `backend/apps/feedback/menu.py:4-6`, `templates/icons/feedback.html` | Пункт «Обратная связь» `/feedback/`, порядок 9, `visible` для всех, иконка-svg `currentColor` ✓; точные числа обновлены: `test_feedback_models.py:48-57` (меню 38, порядок 9), `test_instructions_deploy.py:214` (38) ✓ | верно |
| 6 | `test_feedback_models.py:36-45`, `test_permissions.py:45` | Право только у администратора (`[r.name for r in Role.objects.filter(permissions=permission)] == [ADMIN_ROLE]`), три встроенные роли (`count == 3`), `test_permissions` — точный перечень с `feedback.manage` | верно |
| 7 | `backend/apps/feedback/management/commands/setup_feedback_role.py` | Идемпотентность: роль ищется по имени, встроена — отказ; право дополняется только при отсутствии; назначение — `set_user_roles(target, [*current, role])` с сохранением прежних; поиск по `vasilkov@` с_guard_ «ровно один неуволенный сотрудник»; актёр — активный администратор; вывод — только имена/числа, секретов нет. Тесты `test_feedback_role.py:12-36` покрывают повторный запуск и случай двух кандидатов | верно |
| 8 | Артефакты | `crm-work/slice045/setup-role.log` — роль создана и назначена (pk 5, прежняя «Сотрудник ИТ» сохранена); `stand-check.md` — 3 встроенные роли, `feedback.manage=True`, `feed.moderate=False`, доступы 200/200/200/403 ✓ | верно |
| 9 | Точные числа старых тестов (`1bd4c43b`, `3c5e1ac3`, `d3e3262b`, `ebf47d5b`) | Пересчёт сверен: права 38→39 и у админа 38 (`test_collabs_deploy.py:43,48`, `test_zabbix_deploy.py`), хвост INSTALLED_APPS (`test_feed_deploy.py`, `test_messenger_deploy.py` — сдвиг −11…−4 и `+10`), purposes 12 и подписи (`test_messenger_boundaries.py:550-556`), каталог 67→69 (`test_collabs_deploy.py:101`), `test_lists_seed.py` — до seed 38, после 39 (в `e52f566b` было ошибочно 39/39, исправлено в `1bd4c43b` — итог верный). Ослаблений вида `>=` вместо `==` не внесено | верно |
| 10 | `backend/tests/test_feedback_deploy.py:25` | Слабая проверка `assert '/' in feedback.css` — тривиально истинна; по-видимому задумывался контроль «без литеральных цветов» (его уже несёт `test_theme.py::test_no_literal_colors_outside_theme`, `feedback.css` входит в обход `STATIC.rglob("*.css")`) | замечание (косметика) |
| 11 | `crm-work/slice045/full.log` | Артефакт полного прогона обрезан на ~2% и содержит `E` и `F` (~117-й и ~129-й тесты сборочного порядка — область `test_approvals_*`/`test_audit`, до файлов feedback); финальной сводки нет. Заявленная оркестратором зелёность suites первичным логом с HEAD `b3f6eb05` по этому файлу не подтверждается | замечание уровня приёмки: T-45023 обязателен полный лог (секреты — `***`) |

## Вывод

Этап 1 (каркас, право, роли, меню, модели, миграции, команда роли) принят:
реализация и тесты соответствуют SPEC-045/PLAN-045, миграции аддитивны и
идемпотентны, право выдано только администратору, три встроенные роли не тронуты,
`PollOption` — `SET_NULL` с индексом, команда создания роли идемпотентна и
подтверждена стендом. Требуют фиксации на приёмке: полный лог suite (№ 11) и
мелкая правка бессмысленной проверки (№ 10).

## Что не проверялось и почему

- Фактический прогон тестов — на ревьюерской машине нет Django/Docker;
  проверка по коду, дифам и артефактам оркестратора.
- Этапы 2–5 (службы, страницы, модерация, опросы, вход) — другие отчёты
  `CODE-045-stage2…5`.
- p95/NFR-907 на стенде — уровень приёмки (T-45023).
