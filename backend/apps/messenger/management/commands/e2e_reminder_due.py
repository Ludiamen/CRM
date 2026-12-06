"""Сдвиг напоминаний о сообщениях на стенде (только при E2E_STAND=1; SPEC-030).

`e2e_reminder_due`: все ожидающие напоминания переводятся на минуту назад, затем
выполняется обход `reminders.run`. Вывод — одна строка
`reminder_due: shifted=<строк> notified=<уведомлений>`.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.messenger.models import MessageReminder
from apps.messenger.services import reminders
from apps.messenger.stand import require_stand


class Command(BaseCommand):
    help = "Сдвигает ожидающие напоминания назад и запускает обход (только при E2E_STAND=1)."

    def handle(self, *args, **options):
        require_stand()
        now = timezone.now()
        shifted = (MessageReminder.objects
                   .filter(state=MessageReminder.State.PENDING)
                   .update(remind_at=now - timedelta(minutes=1)))
        result = reminders.run(now)
        self.stdout.write(f"reminder_due: shifted={shifted} notified={result.reminded}")