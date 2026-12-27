---
id: ACCEPT-046
вид: отчёт
статус: черновик
версия: 1
зависит_от: SPEC-046, PLAN-046, TASKS-046
---

# Приёмка среза 046: комментарии к обращениям обратной связи

Срез реализован по утверждённым SPEC-046, PLAN-046 и TASKS-046 (подписаны
владельцем 2026-12-27) и дизайну
`docs/superpowers/specs/2026-12-27-feedback-comments-design.md`.

## Что сделано

- **Модель и миграция:** `FeedbackComment` в `apps/feedback` (`item` CASCADE,
  `author` PROTECT, `text`, `created_at`, `edited_at`, `deleted_at`, индекс
  `feedback_comment_item_idx`); миграция `feedback 0002_feedback_comments`
  только создаёт таблицу; `default_permissions=()`.
- **Служба `apps/feedback/services/comments.py`:** `add`, `edit`, `remove`
  (валидация strip 1…2000, правка/удаление только автором, удаление
  модератором с `feedback.manage`, мягкое удаление, аудит без текста/ПДн/ссылок)
  и уведомление `feedback.comment` автору обращения и держателям права, кроме
  автора комментария и без дублей; правка/удаление уведомлений не шлют.
- **Страницы и интерфейс:** `POST /feedback/<id>/comments/`,
  `POST /feedback/comments/<id>/edit/`, `POST /feedback/comments/<id>/delete/`;
  блок «Обсуждение» в карточке (автор, время, «изменено», серая запись
  «Комментарий удалён» без текста), формы добавления/правки/удаления,
  редирект на якорь `#feedback-comment-<id>`, стили в `feedback.css` на
  токенах, без inline-скриптов/стилей, 360 px.
- **Уведомления и журнал:** вид `feedback.comment` (order 83, портальный, без
  текста/ПДн), каталог 69 → 70; события `feedback.comment_added/edited/deleted`
  с `object_type="feedback.comment"`, русские подписи включая `item` и
  `by_moderator`.
- **Совместимость:** миграция только добавляет таблицу; права, меню, роли,
  `StoredFile`, `POINTS`, cron и `polls` не менялись.

## Требования

| Требование | Где закрыто |
|---|---|
| FR-1314 | `test_feedback_comments.py` (порядок, автор, время, «изменено», серое состояние), браузер 046 |
| FR-1315 | `test_feedback_comments.py` (add, пусто/2001, ошибка у поля, аноним 302, гость 403) |
| FR-1316 | `test_feedback_comments.py` (правка/удаление своего, чужой 403, модератор удаляет чужой, удалённый нельзя править/удалить) |
| FR-1317 | `test_feedback_comments.py` (мягкое удаление, текст отсутствует в разметке/журнале/уведомлениях) |
| FR-1318 | `test_feedback_comments.py` (получатели, self/дубли, без текста/ПДн, url), `test_notify_catalog*.py`, `test_notify_prefs.py` |
| FR-1319 | `test_feedback_comments.py` (три события, русские подписи, отсутствие текста/ПДн/ссылок), `test_audit.py` (подписи), существующие тесты прав `/audit/` (`audit.view`) |
| FR-1320 | `test_feedback_comments.py` (разметка/экранирование/отсутствие inline), `test_theme.py`, браузер 360 px |
| FR-1321 | регрессия `test_feedback_*`, `test_notify_catalog*`, `test_notify_prefs`, `test_kb_boundaries`, `test_collabs_deploy`, `test_messenger_deploy`, `test_zabbix_deploy`, `test_messenger_notify_2`, полный прогон |
| NFR-911 | `test_feedback_comments.py` (SQL 1 и 50 комментариев равны), стенд `crm-work/slice046/perf.log`: 32/32, p95 55,3 мс |
| NFR-912 | `test_feedback_comments.py` (экранирование, отсутствие текста в журнале/уведомлениях, CSRF-маршруты), код службы |
| NFR-913 | `test_feedback_comments.py`, `test_theme.py`, браузер 360 px |

## Проверки

- **Целевые тесты:** 166 тестов по срезу и точным числам каталога — 164
  passed после первого прогона; два оставшихся точных числа `test_notify_catalog_2`
  исправлены (`6416b88f`), после чего `test_notify_catalog_2.py` — 24 passed;
  `test_audit.py::test_audit_every_written_key_has_russian_label` и
  `test_feedback_comments.py` — 10 passed (после подписей `by_moderator` и
  `item`, `551f7d0c`/`3c5c482f`).
- **Полный серверный прогон (T-46011):** `crm-work/slice046/full.log` —
  **6676 passed, 5 deselected, 3 warnings** за 55:27, `full.exit=0` на коде
  `3c5c482f` в исправленном тестовом окружении (`SMTP_HOST=mailpit`,
  `SMTP_PORT=1025`, `SMTP_SECURITY=none`, пустые `SMTP_USER`/`SMTP_PASSWORD`,
  здоровый ClamAV); падений нет.
- **Ворота SDD:** `python3 tools/sdd.py проверить` — 0 ошибок, 4 прежних
  предупреждения вне среза 046; `python3 -m unittest discover -s tools -p
  "test_*.py"` — 176 OK (1 skipped).
- **Стенд T-46009:** `https://192.168.202.111:8031/health/` — 200; образы
  `web`, `web-heavy`, `nginx` пересобраны; миграция `feedback 0002` применена
  (в журнале миграций `0001_initial`, `0002_feedback_comments`);
  `crm-work/slice046/stand-check.md`.
- **Браузер T-46010 (Яндекс Браузер, Playwright):** 8/8 проверок — обращение,
  добавление комментария, уведомление автору без текста, удаление чужого
  модератором (серая запись), правка своего с пометкой «изменено», 360 px;
  `crm-work/slice046/browser/results.json`, 5 скриншотов.
- **NFR-911 T-46011:** `crm-work/slice046/perf_check.py` на стенде:
  `one_comment_sql=32 fifty_comments_sql=32 p95_ms=55.3`, временные данные и
  сессия удалены; `crm-work/slice046/perf.log`.
- **Ревью кода:** независимый ревьюер `alibaba-token-plan/qwen3.8-flash`:
  этап 1 — «Годен», этап 2 — «Годен», блокеров нет
  (`docs/reviews/CODE-046-stage1.md`, `CODE-046-stage2.md`).
- **Ревью приёмки:** независимый ревьюер `alibaba-token-plan/qwen3.8-flash` — **«Годна», блокеров нет** (`docs/reviews/ACCEPT-046.md`, версия 1).

## Остаточные замечания (не блокеры)

- Комментарии плоские, без вложений, реакций, веток и `@`-упоминаний; история
  правок не хранится; восстановление удалённого не предусмотрено.
- Уведомление `feedback.comment` портальное по умолчанию, без внешних каналов
  в MVP; получатели — автор обращения и держатели `feedback.manage`.
- Редкие сбои тестового помощника входа `support.logged_in` и
  segfault Python/GC при создании отдельной тестовой БД в
  `test_feed_retention.py` остаются известными ограничениями полного прогона
  (не связаны с кодом 046).
- Отдельные узкие тесты на CSRF-отказ, ровно 2000 знаков и 404-кейсы
  комментария не выделены; границы 1/2001, права 403/302, экранирование и
  отсутствие утечек закрыты; общий CSRF-механизм портала сохраняется.
