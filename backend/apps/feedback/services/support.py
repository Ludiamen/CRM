"""Поддержка обращений одним голосом (SPEC-045 FR-1305)."""
from django.db import transaction
from django.utils import timezone

from apps.feedback.models import FeedbackSupport
from apps.feedback.services.errors import FeedbackError


def toggle(user, item) -> bool:
    if item.author_id == user.pk:
        raise FeedbackError("own_support", "", "Нельзя поддержать своё обращение.")
    with transaction.atomic():
        row = FeedbackSupport.objects.filter(item=item, user=user).first()
        if row is not None:
            row.delete()
            return False
        FeedbackSupport.objects.create(item=item, user=user, created_at=timezone.now())
        return True
