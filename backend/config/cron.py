"""Ночные задания портала для `rq cron config.cron` (T-232, FR-011, FR-039, PLAN-001, «Запуск»).

Отдельный сервис `scheduler` запускает `rq cron config.cron`: модуль загружается им, а
каждое зарегистрированное задание уходит в очередь и исполняется рабочим процессом.
Очереди — `files`, `mail`, `maintenance`, `inbox` и `notify` (`RQ_QUEUES` в `config/settings.py`); прежние ночные очистки идут через `mail`.
Журнал событий не очищается никаким заданием: срок его хранения не меньше трёх лет.
"""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.apps import apps  # noqa: E402
from rq.cron import register  # noqa: E402

from apps.core.services.retention import (  # noqa: E402
    purge_expired_links, purge_expired_sessions, purge_login_history)
from apps.core.tasks import (platform_heartbeat, purge_ip_rules, purge_quarantine, purge_search_stats,
                             requeue_pending_scans)  # noqa: E402
from apps.integrations.zabbix.tasks import zabbix_retention  # noqa: E402
from apps.knowledge.tasks import purge_trash  # noqa: E402
from apps.lists.tasks import process_launch_tick, remind_deadlines  # noqa: E402
from apps.notify.tasks import notify_retention, notify_tick  # noqa: E402
from apps.org.tasks import (purge_history, purge_previews, purge_reasons, purge_reports, report_reminders,
                            sync_absences)  # noqa: E402
from apps.servicedesk.tasks import (  # noqa: E402
    anonymize_tickets, autoclose, poll_mailbox, purge_inbound, purge_orphan_files,
    purge_requester_previews, reconcile_assignees, requeue_inbound)

QUEUE = "mail"

# Ночью, когда на портале тихо; минуты разведены, чтобы очистки не шли одновременно
register(purge_login_history, queue_name=QUEUE, cron="10 3 * * *", name="purge_login_history")
register(purge_expired_links, queue_name=QUEUE, cron="20 3 * * *", name="purge_expired_links")
register(purge_expired_sessions, queue_name=QUEUE, cron="30 3 * * *", name="purge_expired_sessions")

# Путь фото (T-2216): часовой подбор ожидающих проверки и ночная очистка карантина
register(requeue_pending_scans, queue_name=QUEUE, cron="0 * * * *", name="requeue_pending_scans")
register(purge_quarantine, queue_name=QUEUE, cron="50 3 * * *", name="purge_quarantine")

# Загрузки среза 002 (T-2218): неподтверждённые предпросмотры сотрудников и календаря старше суток
register(purge_previews, queue_name=QUEUE, cron="40 3 * * *", name="purge_import_previews")

# Отсутствия (срез 025, FR-1048): активация в 00:05 по Москве (21:05 UTC предыдущего дня),
# чтобы заявки отсутствующего вернулись в очередь в начале дня.
register(sync_absences, queue_name="maintenance", cron="5 21 * * *", name="sync_absences", job_timeout=600)
register(purge_reasons, queue_name="maintenance", cron="20 0 * * *", name="purge_absence_reasons", job_timeout=600)
register(purge_history, queue_name="maintenance", cron="20 0 * * *", name="purge_absence_history", job_timeout=600)
# Рабочие отчёты (срез 026, FR-1067/FR-1070): напоминание в 09:00 MSK, очистка в 00:40 MSK.
register(report_reminders, queue_name="maintenance", cron="0 6 * * *", name="report_reminders", job_timeout=300)
register(purge_reports, queue_name="maintenance", cron="40 21 * * *", name="purge_reports", job_timeout=600)

# Сервис-деск (срез 003, T-3240). Время `rq cron` — по UTC; ночные задания назначены по Москве минус три часа
# (после резервной копии 01:30 по Москве). Каждому заданию задан предел выполнения `job_timeout`, секунд.
register(poll_mailbox, queue_name="inbox", cron="* * * * *", name="poll_mailbox", job_timeout=600)
register(requeue_inbound, queue_name="inbox", cron="*/5 * * * *", name="requeue_inbound", job_timeout=300)
register(autoclose, queue_name="maintenance", cron="5 * * * *", name="autoclose", job_timeout=600)
register(reconcile_assignees, queue_name="maintenance", cron="25 * * * *", name="reconcile_assignees", job_timeout=600)
register(purge_inbound, queue_name="maintenance", cron="10 23 * * *", name="purge_inbound", job_timeout=600)
register(anonymize_tickets, queue_name="maintenance", cron="20 23 * * *", name="anonymize_tickets", job_timeout=600)
register(purge_requester_previews, queue_name="maintenance", cron="30 23 * * *", name="purge_requester_previews",
         job_timeout=300)
register(purge_orphan_files, queue_name="maintenance", cron="50 23 * * *", name="purge_orphan_files", job_timeout=600)

# Уведомления (срез 004, T-4240). Обход доставок — каждые 30 секунд в очереди `notify` (её читает `worker-notify`);
# ночное хранение — 23:40 по UTC (02:40 по Москве, после копии 01:30 и мимо заданий среза 003).
register(notify_tick, queue_name="notify", interval=30, name="notify_tick", job_timeout=120)
register(notify_retention, queue_name="maintenance", cron="40 23 * * *", name="notify_retention", job_timeout=600)

# База знаний (срез 005, T-5240, FR-417). Окончательное удаление статей из корзины — 23:45 по UTC (02:45 по Москве):
# между `notify_retention` (23:40) и `purge_orphan_files` (23:50).
register(purge_trash, queue_name="maintenance", cron="45 23 * * *", name="purge_trash", job_timeout=600)

# Списки (срез 006, T-6240, FR-530). Напоминания о сроках — 05:00 по UTC (08:00 по Москве), когда резервная копия и ночные
# очистки уже закончились; записи списков хранятся без срока, поэтому задания их очистки нет.
register(remind_deadlines, queue_name="maintenance", cron="0 5 * * *", name="lists_reminders", job_timeout=600)
register(process_launch_tick, queue_name="maintenance", cron="* * * * *", name="lists_process_launch", job_timeout=300)

# Лента (срез 007, T-7233, FR-618, FR-638). Напоминания о событиях — каждую минуту в очереди `notify` (её читают две
# копии worker-notify); очистка по сроку хранения — 23:35 по UTC (02:35 по Москве), между `purge_requester_previews`
# (23:30) и `notify_retention` (23:40). Модуль отключаемый: импорт его задач и обе записи — под одной проверкой
# `apps.is_installed`, без ленты расписание прежних заданий не меняется (CONTRACT-007, раздел 1.2).
if apps.is_installed("apps.feed"):
    from apps.feed.tasks import remind_events, retention_night  # noqa: E402

    register(remind_events, queue_name="notify", cron="* * * * *", name="feed_reminders", job_timeout=120)
    register(retention_night, queue_name="maintenance", cron="35 23 * * *", name="feed_retention", job_timeout=600)

# Мессенджер (срез 008): срок хранения сообщений — ночью в `maintenance`, 23:55 (T-8220, CONTRACT-008 1.2).
# Чат-боты (срез 032, T-32013): обход доставок — каждые 30 секунд в `notify`, как `notify_tick`;
# очистка журнала доставок — 04:25 UTC (07:25 МСК), после `purge_search_stats` (04:05). Модуль
# отключаемый: обе записи живут под общей проверкой `apps.is_installed`.
if apps.is_installed("apps.messenger"):
    from apps.messenger.tasks import bots_retention, bots_tick  # noqa: E402
    from apps.messenger.tasks import reminders_tick as messenger_reminders  # noqa: E402
    from apps.messenger.tasks import retention_night as messenger_retention_night  # noqa: E402

    register(messenger_retention_night, queue_name="maintenance", cron="55 23 * * *",
             name="messenger_retention", job_timeout=600)
    register(messenger_reminders, queue_name="notify", cron="* * * * *",
             name="messenger_reminders", job_timeout=120)
    register(bots_tick, queue_name="notify", interval=30, name="bots_tick", job_timeout=120)
    register(bots_retention, queue_name="maintenance", cron="25 4 * * *", name="bots_retention",
             job_timeout=600)

# Задачи (срез 009): напоминания и сводка — в `maintenance` по расписанию, ночная уборка — 23:42 по UTC
# (02:42 по Москве), между `notify_retention` (23:40) и `purge_trash` (23:45). Модуль отключаемый: импорт
# заданий и три записи — под одной проверкой `apps.is_installed` (T-9009, CONTRACT-009 1.2).
if apps.is_installed("apps.tasks"):
    from apps.tasks.tasks import tasks_digest, tasks_reminders, tasks_retention  # noqa: E402
    from apps.tasks.tasks import tasks_templates_due, tasks_time_closures  # noqa: E402

    register(tasks_reminders, queue_name="maintenance", cron="*/5 * * * *", name="tasks_reminders", job_timeout=300)
    register(tasks_digest, queue_name="maintenance", cron="*/15 * * * *", name="tasks_digest", job_timeout=300)
    register(tasks_retention, queue_name="maintenance", cron="42 23 * * *", name="tasks_retention", job_timeout=600)
    register(tasks_templates_due, queue_name="maintenance", cron="*/5 * * * *", name="tasks_templates_due",
             job_timeout=300)
    register(tasks_time_closures, queue_name="maintenance", cron="*/5 * * * *", name="tasks_time_closures",
             job_timeout=300)

# Поручения (срез 010): напоминания и сводка в `maintenance`, ночная уборка — 23:43 UTC (02:43 МСК), между
# `tasks_retention` (23:42) и `purge_trash` (23:45). Модуль отключаемый и требует `apps.tasks`.
if apps.is_installed("apps.instructions") and apps.is_installed("apps.tasks"):
    from apps.instructions.tasks import instructions_digest, instructions_reminders, instructions_retention  # noqa: E402

    register(instructions_reminders, queue_name="maintenance", cron="*/5 * * * *", name="instructions_reminders",
             job_timeout=300)
    register(instructions_digest, queue_name="maintenance", cron="*/15 * * * *", name="instructions_digest",
             job_timeout=300)
    register(instructions_retention, queue_name="maintenance", cron="43 23 * * *", name="instructions_retention",
             job_timeout=600)

# Сроки и отчёты заявок (срез 011): напоминания SLA каждые 5 минут и ежечасная проверка окна сводки в
# `maintenance`; тела заданий появятся в Этапе 3 (T-11207, T-11211).
from apps.servicedesk.tasks import sla_digest, sla_tick  # noqa: E402

register(sla_tick, queue_name="maintenance", cron="*/5 * * * *", name="servicedesk_sla_tick", job_timeout=300)
register(sla_digest, queue_name="maintenance", cron="10 * * * *", name="servicedesk_sla_digest", job_timeout=300)

# Автоматизация (срез 013): отложенные действия — каждую минуту в `notify`, пороги задач — каждые 5 минут в
# `maintenance`. Модуль отключаемый: без `apps.automation` расписание прежних заданий не меняется.
if apps.is_installed("apps.automation"):
    from apps.automation.tasks import automation_retention, automation_tick, tasks_automation_tick  # noqa: E402

    register(automation_tick, queue_name="notify", cron="* * * * *", name="automation_tick", job_timeout=120)
    register(tasks_automation_tick, queue_name="maintenance", cron="*/5 * * * *", name="tasks_automation_tick",
             job_timeout=300)
    # Срез 039: запуски и действия старше трёх лет — 04:45 UTC (07:45 МСК).
    register(automation_retention, queue_name="maintenance", cron="45 4 * * *", name="automation_retention",
             job_timeout=600)

# Календарь (срез 041): внешние ICS/CalDAV-календари — каждые 15 минут.
if apps.is_installed("apps.calendar"):
    from apps.calendar.tasks import external_calendars_tick  # noqa: E402

    register(external_calendars_tick, queue_name="maintenance", cron="*/15 * * * *",
             name="external_calendars_tick", job_timeout=600)

# Согласования (срез 014): напоминания о сроке и выбывшие участники — каждую минуту в `notify`.
if apps.is_installed("apps.approvals"):
    from apps.approvals.tasks import approvals_tick  # noqa: E402

    register(approvals_tick, queue_name="notify", cron="* * * * *", name="approvals_tick", job_timeout=120)

# Портал и поиск (срез 027, PLAN-027): просроченные правила стоп-листа — 03:55 UTC (06:55 МСК),
# старые счётчики поиска — 04:05 UTC (07:05 МСК), после ночных очисток прошлых срезов.
register(purge_ip_rules, queue_name="maintenance", cron="55 3 * * *", name="purge_ip_rules", job_timeout=300)
register(purge_search_stats, queue_name="maintenance", cron="5 4 * * *", name="purge_search_stats", job_timeout=300)

# Диск (срез 031, PLAN-031): корзина старше срока — 04:15 UTC (07:15 МСК).
if apps.is_installed("apps.disk"):
    from apps.disk.tasks import purge_trash as disk_purge_trash  # noqa: E402

    register(disk_purge_trash, queue_name="maintenance", cron="15 4 * * *", name="disk_purge_trash",
             job_timeout=600)

# Zabbix (срез 034, T-34012, FR-1211): события старше года — 04:30 UTC (07:30 МСК), после чистки диска.
register(zabbix_retention, queue_name="maintenance", cron="30 4 * * *", name="zabbix_retention", job_timeout=600)

# Эксплуатация (срез 037, FR-1228): отметка живущего планировщика раз в минуту.
register(platform_heartbeat, queue_name="maintenance", interval=60, name="platform_heartbeat", job_timeout=60)
