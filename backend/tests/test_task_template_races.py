"""Гонки планового запуска (T-18009, NFR-761).

Модуль без `pytest.mark.django_db`: уборка тестовых строк идёт под владельцем
схемы (алиас `migrate`), а pytest-django запрещает его в общем маркере.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from django.db import connection, connections, transaction

from apps.tasks.services import templates
from tests import support
from tests.test_task_template_runs import START, setup_schedule


def _cleanup(owner):
    """Убрать только строки теста; сотрудника оставить — на него ссылается журнал (PROTECT)."""
    Task = support.model("tasks.Task")
    AuditEvent = support.model("core.AuditEvent")
    with transaction.atomic(using="migrate"):
        TaskTemplate = support.model("tasks.TaskTemplate")
        template_ids = [str(pk) for pk in TaskTemplate.objects.using("migrate").filter(
            owner_id=owner.pk).values_list("pk", flat=True)]
        task_ids = [str(pk) for pk in Task.objects.using("migrate").filter(
            author_id=owner.pk).values_list("pk", flat=True)]
        TaskTemplate.objects.using("migrate").filter(owner_id=owner.pk).delete()
        Task.objects.using("migrate").filter(author_id=owner.pk).delete()
        AuditEvent.objects.using("migrate").filter(actor_id=owner.pk).delete()
        AuditEvent.objects.using("migrate").filter(
            object_type__in=("tasks.template", "tasks.template_schedule"), object_id__in=template_ids,
        ).delete()
        AuditEvent.objects.using("migrate").filter(
            object_type__in=("tasks.task", "tasks.template_run"), object_id__in=task_ids,
        ).delete()


@pytest.mark.parametrize("second", ["run", "pause"])
def test_two_workers_one_task(monkeypatch, django_db_setup, django_db_blocker, second):
    from apps.tasks.services import template_runs

    with django_db_blocker.unblock():
        owner, template, schedule = setup_schedule(monkeypatch, deadline_days=1)
        started = Event()

        def competing():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                started.set()
                if second == "run":
                    return template_runs.run_due(now=START)
                return template_runs.pause_schedule(owner, template.pk).state
            finally:
                connections.close_all()

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    assert template_runs.run_due(now=START) == 1
                    pending = pool.submit(competing)
                    assert started.wait(5)
                assert pending.result(timeout=15) == (0 if second == "run" else "paused")
            assert support.model("tasks.Task").objects.filter(author=owner).count() == 1
            assert schedule.runs.count() == 1
            if second == "run":
                assert template_runs.run_due(now=START + timedelta(hours=1)) == 0
        finally:
            _cleanup(owner)


def test_stop_and_delete_serialize_with_run(monkeypatch, django_db_setup, django_db_blocker):
    from apps.tasks.services import template_runs

    with django_db_blocker.unblock():
        owner, template, schedule = setup_schedule(monkeypatch)
        started = Event()

        def deleting():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                started.set()
                templates.delete_template(owner, template.pk)
            finally:
                connections.close_all()

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    assert template_runs.run_due(now=START) == 1
                    pending = pool.submit(deleting)
                    assert started.wait(5)
                pending.result(timeout=15)
            schedule.refresh_from_db()
            assert schedule.state == "finished"
            assert schedule.runs.count() == 1
            assert schedule.runs.get().task is not None
            assert template_runs.run_due(now=START + timedelta(days=2)) == 0
        finally:
            _cleanup(owner)
