"""Сброс данных групп на стенде (срез 021; SPEC-021, T-21003).

Регистрируется после задач: `e2e_reset_stand` вызывает точки в обратном
порядке, поэтому группы стираются первыми. Удаление группы обнуляет
`Task.group` и `TaskTemplate.group` через `SET_NULL` до сброса задач.
Потоки удаляются каскадом вместе с группами (срез 022).
"""
from django.conf import settings
from django.db import transaction


def stand_reset() -> None:
    """Стереть группы с потоками, приглашения, заявки и состав в одной транзакции."""
    from apps.groups.models import Group, GroupInvite, GroupMember, GroupRequest

    alias = "migrate" if "migrate" in settings.DATABASES else "default"
    with transaction.atomic(using=alias):
        GroupRequest.objects.using(alias).all().delete()
        GroupInvite.objects.using(alias).all().delete()
        GroupMember.objects.using(alias).all().delete()
        Group.objects.using(alias).all().delete()
