# Передача между сессиями — портал ИТ-отдела (CRM)

**Дата: 2026-12-04. Срез 025 «Отсутствия и согласование» (CAP-09, CAP-80)
принят владельцем с ограничениями. `main` — `9d9e63a`; push делает
только владелец. Идёт 026: CAP-07 схема структуры, CAP-81 рабочие отчёты,
CAP-76 автосообщения о приёме/увольнении. SPEC-026 v2 доведена до
«на-проверке»; независимое ревью `openai/gpt-6.1-sol` — «годен к подписи»,
0 открытых находок. Следующий шаг — подпись владельца, затем PLAN/TASKS.
Код 026 не начат.**

История ранних срезов — `crm-work/HANDOFF-before-slice012.md` (вне git)
и `docs/reviews/`; отчёты 025 — `docs/reviews/CODE-025-stage1…5.md`,
`docs/reviews/ACCEPT-025.md`.

## Состояние репозитория

- Ворота: `python3 tools/sdd.py проверить` — **329 документов, 0 ошибок,
  1 предупреждение** (устаревшая ссылка в архивном `CODE-025-stage1.md`).
- Инструменты: `python3 -m unittest discover -s tools -p "test_*.py"` —
  **176 OK**.
- Вне git: `crm-work/`, `AGENTS.md`, `opencode.jsonc`, `.openchamber/`.
- Последние коммиты: `a67f883` (приёмка 025), `ce70fa0` (ревью приёмки),
  `b471802` (приёмка), `e9cf528` (E2E 025).

## Срез 025 — принят с ограничениями

- **Документы (подписаны):** REF-SRC v20 (SRC-837…848),
  REF-MOD-COMPANY v2, ADR-0025, SPEC-025, PLAN-025, TASKS-025.
- **Код:** `apps.org` — `AbsenceType`, `AbsenceSettings`, `Absence`,
  `AbsenceReleaseTicket`; миграция `org 0003_absences` (preliminary-перенос
  старых отметок) и `core 0021_remove_unavailability` (сверка + удаление
  четырёх полей User). Службы `approvers`, `absences`, `availability`,
  `absence_visibility`; страницы `/absences/`, `/settings/absences/`;
  CSV; меню «Отсутствия» order 25; cron `sync_absences` 00:05 MSK и
  очистка 03:20 MSK; пять видов уведомлений 280–284.
- **Полный прогон:** `crm-work/slice025/full4.log` — **5813 прошли,
  0 упали, 3 deselected** (1:11:08). Первый `full.log` выявил 31 устаревший
  точный список/счётчик — обновлены; `full3.log` — 5810/3, три падения
  были полями `NotificationKind` после `once`, исправлены.
- **E2E:** `crm-work/slice025/browser/run-t25.sh <browser>`; 3 теста ×
  4 браузера = 3/3 в Chromium, Firefox, Edge, Яндекс.
  `backend/tests/e2e/test_t25_absences.py`: создание/отмена больничного,
  форма/CSV, 360 px списка.
- **Приёмка:** `specs/025-absences/acceptance.md`; ревью
  `docs/reviews/ACCEPT-025.md` v2 — «обоснована с ограничениями»;
  решение владельца 2026-12-04 — принят с ограничениями.
- **Backlog 025:** временной NFR-792 (≤1 с, p50/p95, `measure025.log`)
  не измерен; T-25029 — только 3 из 6 E2E (нет согласования отпуска,
  отказа, создания руководителем, переноса legacy в браузере);
  отдельный `test_absence_audit.py` FR-1051 не создан (есть только аудит
  создания). Критерий закрытия — замер, три E2E, полный аудит.

## Стенд

- Применены `org 0003_absences` и `core 0021_remove_unavailability`.
  Образы `web` и `nginx` пересобраны, `web`/`web-heavy`/`nginx`
  пересозданы; `standtools` тоже пересоздан (иначе `e2e_admin` старым
  образом падал).
- **Сброс не выполнялся.** В стенде синтетика прежних срезов и записи
  браузерных прогонов 025. Сброс — только по решению владельца.
- `E2E_ADMIN_CMD` → `docker compose … --profile dev exec -T standtools
  python manage.py e2e_admin --email {email}`.

## Рабочие команды

- Тесты: `docker compose -p crm -f deploy/docker-compose.yml --profile test
  run --rm -T test tests -q`; точечно — `<файлы относительно backend/>`.
- После кода/шаблонов: `docker compose … build web`; после CSS/JS —
  `build nginx`; затем `up -d --force-recreate web web-heavy nginx`.
- Миграции стенда: `docker compose … run --rm -T migrate` (после
  `build web`, иначе старый образ не видит новую миграцию).
- Тестовая БД: общий замок `crm-work/slice025/test.lock`; полные прогоны
  через `systemd-run --user` с `*.status/*.log/*.exit`, ждать событие.
  Перед новым прогоном при зависании проверить/снять сессии `test_crm`.

## Технические заметки 025 (сэкономят круги)

- **Границы приложений:** `apps.org` не импортирует `apps.notify` и
  `apps.servicedesk`; `apps.servicedesk` не импортирует `apps.org.models`.
  Уведомления — через события и `NotificationKind.build`; активация
  отсутствия публикует `availability.changed` (`source=absence`), возврат
  заявок делает `servicedesk.services.distribution.on_availability_changed`
  через публичные `org.services.absences.{release_progress,still_valid,
  mark_released}`.
- **`NotificationKind.once`:** новое поле; `notify.dispatch.on_event`
  использует `create_once` для видов отсутствий. Точные списки полей/каталога
  обновлены: каталог **62 вида**.
- **Точные числа после 025:** `extensions.POINTS` — 31; cron `register` —
  38; меню администратора — 26 пунктов; «Отсутствия» order 25; каталог 62.
  При новых видах/пунктах обновлять `test_extensions`, `*_deploy`,
  `test_notify_catalog*`, `test_notify_prefs`, `test_org_permissions`,
  `test_permissions`.
- **Модель отсутствия:** `version`, `release_epoch`,
  `release_applied_epoch`, `legacy_stage` (`preliminary|final`), прогресс
  `AbsenceReleaseTicket(absence,epoch,ticket)`. Пересечения — advisory-замок
  `org:absence:user:<id>` + проверка pending/approved; preliminary не
  участвуют. Эпоха повышается только при смене покрытия сегодня.
- **Возврат заявок:** одна заявка — одна транзакция `return_ticket_from`
  (Ticket → QueueRule), `progress.mark_done` в той же транзакции; устаревшая
  эпоха прекращает проход; повтор идемпотентен.
- **Даты/окна:** `busy_ranges` переводит aware-границы в Europe/Moscow;
  конец окна полуоткрытый. `add_months` прижимает день к концу месяца.
- **PII:** тип/причина/комментарий не попадают в журнал, события и внешние
  уведомления; CSV — только сотрудник/тип/даты/состояние, причина и
  комментарий исключены; формула экранируется.
- **E2E:** `tests/e2e` использует `.venv` и `crm-work/slice025/browser/
  run-t25.sh`; без пересозданного `standtools` `e2e_admin` падает.

## Срез 026 — спецификация готова к подписи

- `specs/026-structure-reports-announcements/spec.md` v2 — статус
  «на-проверке». CAP-07 FR-1054…1058, CAP-81 FR-1059…1071, CAP-76
  FR-1072…1077; NFR-800…808; 9 сценариев и трассировка P1…P33.
- Факты и решения — `crm-work/slice026/facts.md` (вне git).
- Независимое ревью — `docs/reviews/SPEC-026.md` v3, модель
  `openai/gpt-6.1-sol`, автор DeepSeek Flash. Круги 1–2 (12 находок)
  закрыты, круг 3 — «годен к подписи», 0 открытых.
- Подпись владельца — `python3 tools/sdd.py подписать
  specs/026-structure-reports-announcements/spec.md "Максим"`.
- После подписи — PLAN-026 и TASKS-026; только затем код. В коде 026
  ожидаются: `org.WorkReport`, `WorkReportRecipient`, настройки отчётов и
  автосообщений, `feed.Post.service`, событие `core.user_activated` с
  `transition_id`, страницы `/structure/schema/`, `/reports/`,
  `/reports/settings/`, `/settings/announcements/`, меню 27, каталог 65,
  cron 40, `POINTS` 31.

## Следующий срез 026 (группа E, вторая часть)

Решение владельца 2026-12-03 и ADR-0025:
- **CAP-07** — схема оргструктуры: холст с карточками, линиями,
  масштабом и поиском, **только чтение**;
- **CAP-81** — рабочие отчёты: **недельные**, получатель — руководитель/
  заместитель, при отсутствии — вышестоящий; подтверждение с оценкой;
- **CAP-76** — автосообщения: **общий чат — приём и увольнение,
  лента — только приём**.
- Источники эталона уже в REF-SRC 20 (SRC-837…848) и REF-MOD-COMPANY v2;
  новые SRC при необходимости — отдельная редакция.
- Порядок: факты по коду/порталу → дополнение REF-MOD (если нужно) →
  SPEC-026 → независимое ревью → подпись владельца → PLAN/TASKS → код.
- Не смешивать с 025: отсутствия уже в `org`; отчёты и схема — новые
  модели/представления, автосообщения — через `feed`/`messenger`.

## Маршрутизация моделей (2026-12-04)

- Go Plus — вход/лимит не восстановлен; Alibaba Token Plan в workspace
  не подключён (квота Standard — до 19:00 MSK 2026-12-04, затем проверять
  только в задаче владельца).
- OpenAI `openai/gpt-6.1-sol` — квота восстановлена, использован для
  ревью 025.
- Прямой DeepSeek: Flash — оркестратор/механика; V4 Pro — только сложный
  код/review с отдельным разрешением; Flash ревьюером не бывает.
- Независимое ревью — модель другого семейства и не ниже класса автора;
  при отсутствии допустимого ревьюера остановиться и сообщить владельцу.

## Правила владельца

- Коммиты агент делает сам; **`git push` — только владелец**.
- Документы подписывает только человек; черновики — до «на-проверке».
- Независимое ревью — другое семейство, не ниже класса автора.
- Работа без простоев: после результата — следующий разрешённый шаг;
  длинные прогоны — `systemd-run` со статусом/логом/exit, ждать событие.
- Вопросы владельцу собирать в одну форму; секреты — `***`; ПДн в задачи
  и отчёты не попадают.
- Сброс стенда и удаление данных — только по решению владельца.
