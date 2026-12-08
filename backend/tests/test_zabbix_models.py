"""T-34001: модели интеграции Zabbix и миграция `zabbix 0001_initial` (PLAN-034, FR-1201, FR-1205, FR-1212).

Поля, ограничения и индексы проверяются по `Meta` и поведением базы; данные установки —
источник «Zabbix», системный заявитель и строка настроек `pk=1`. Обратный шаг проверяется
прямым вызовом `unseed` миграции: заявки держат `Source` и `Requester` через `PROTECT`.
Тела событий и секретов в тестах нет.
"""
import importlib

import pytest
from django.apps import apps as registry
from django.conf import settings
from django.db import IntegrityError, connections, models, transaction
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from apps.core import extensions
from apps.core.services import audit_labels as core_labels
from apps.integrations.zabbix.models import ZabbixEvent, ZabbixSettings
from tests import support
from tests import support_org
from tests import support_servicedesk as sd
from tests.support import model

pytestmark = pytest.mark.django_db

MIGRATION = ("zabbix", "0001_initial")
ACTIONS = ("zabbix.settings_changed", "zabbix.event_opened", "zabbix.event_closed",
           "zabbix.event_duplicate", "zabbix.event_rejected")


class _Schema:
    """Минимум `schema_editor` для прямого вызова шага данных миграции."""

    class connection:
        alias = "default"


def _event(**extra):
    stamp = timezone.now()
    fields = {"event_id": extra.pop("event_id", "evt-1"), "state": "problem", "host": "srv-1",
              "trigger": "CPU load high", "severity": "high", "occurred_at": stamp,
              "result": "opened", "payload_hash": "0" * 64}
    fields.update(extra)
    return ZabbixEvent.objects.create(**fields)


def _unseed():
    module = importlib.import_module("apps.integrations.zabbix.migrations.0001_initial")
    module.unseed(registry, _Schema())


# --- модели -----------------------------------------------------------------------------------------------------

def test_models_have_no_django_permissions_and_expected_fields():
    """PLAN-034, «Модель данных»: поля, длины, `null`/`unique` и правила удаления связей."""
    assert ZabbixSettings._meta.default_permissions == ()
    assert ZabbixEvent._meta.default_permissions == ()

    settings_row = ZabbixSettings
    assert isinstance(settings_row._meta.get_field("enabled"), models.BooleanField)
    assert settings_row._meta.get_field("enabled").default is False
    token = settings_row._meta.get_field("token_hash")
    assert token.max_length == 64 and token.null and token.unique
    ips = settings_row._meta.get_field("allowed_ips")
    assert isinstance(ips, models.JSONField) and ips.default is list
    assert settings_row._meta.get_field("queue").remote_field.on_delete is models.SET_NULL
    assert settings_row._meta.get_field("queue").null
    assert settings_row._meta.get_field("updated_by").remote_field.on_delete is models.PROTECT
    assert settings_row._meta.get_field("updated_at").auto_now

    event = ZabbixEvent
    assert event._meta.get_field("event_id").max_length == 128
    assert event._meta.get_field("event_id").unique
    assert event._meta.get_field("state").max_length == 16
    assert event._meta.get_field("host").max_length == 255
    assert event._meta.get_field("trigger").max_length == 1000
    assert event._meta.get_field("severity").max_length == 16
    assert event._meta.get_field("result").max_length == 16
    assert event._meta.get_field("payload_hash").max_length == 64
    assert event._meta.get_field("ticket").remote_field.on_delete is models.SET_NULL
    assert event._meta.get_field("ticket").null
    assert event._meta.get_field("created_at").default is not None


def test_event_constraints_and_indexes():
    """FR-1205: ограничения `zabbix_event_state_chk`/`zabbix_event_result_chk` и два индекса плана."""
    constraints = {item.name: item for item in ZabbixEvent._meta.constraints}
    assert set(constraints) == {"zabbix_event_state_chk", "zabbix_event_result_chk"}
    assert all(isinstance(item, models.CheckConstraint) for item in constraints.values())

    indexes = {item.name: item for item in ZabbixEvent._meta.indexes}
    assert set(indexes) == {"zabbix_event_lookup", "zabbix_event_created"}
    assert list(indexes["zabbix_event_lookup"].fields) == ["host", "trigger", "-occurred_at"]
    assert list(indexes["zabbix_event_created"].fields) == ["created_at"]
    assert all(len(name) <= 30 for name in {*constraints, *indexes})

    with pytest.raises(IntegrityError), transaction.atomic():
        _event(state="unknown")
    with pytest.raises(IntegrityError), transaction.atomic():
        _event(event_id="evt-2", result="unknown")


def test_install_data_source_requester_and_settings_row():
    """PLAN-034, «Данные установки»: источник `zabbix`, заявитель «Zabbix», выключенная настройка `pk=1`."""
    Source = model("servicedesk.Source")
    source = Source.objects.get(system_code="zabbix")
    assert (source.name, source.name_key, source.order) == ("Zabbix", "zabbix", 50)

    Requester = model("servicedesk.Requester")
    requester = Requester.objects.get(email="zabbix@example.invalid")
    assert requester.full_name == "Zabbix"
    assert requester.origin == "ticket"
    assert requester.client_unit_id is None

    row = ZabbixSettings.objects.get(pk=1)
    assert row.enabled is False
    assert row.queue_id is None and row.token_hash is None and row.allowed_ips == []


def test_app_installed_right_after_mail():
    """FR-1201, FR-1212: `apps.integrations.zabbix` сразу после `apps.integrations.mail`."""
    installed = list(settings.INSTALLED_APPS)
    assert installed.index("apps.integrations.zabbix") == installed.index("apps.integrations.mail") + 1
    assert registry.get_app_config("zabbix").name == "apps.integrations.zabbix"


def test_migration_dependencies():
    """PLAN-034, «Порядок миграций»: `zabbix 0001_initial` зависит от трёх миграций среза."""
    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    dependencies = set(loader.disk_migrations[MIGRATION].dependencies)
    assert {("core", "0025_collabs"), ("org", "0004_reports_announcements"),
            ("servicedesk", "0008_ticket_priority_order")} <= dependencies


def test_menu_item_and_audit_labels_registered():
    """FR-1201, FR-1210: пункт «Настройки Zabbix» (order 69, `settings.portal`) и подписи `zabbix.*`."""
    items = [item for func in extensions.registered("menu_items") for item in func()]
    entry = next(item for item in items if item["url"] == "/settings/zabbix/")
    assert entry["permissions"] == ("settings.portal",)
    assert entry["order"] == 69
    assert entry["icon"] == "icons/gear.html"
    assert entry["title"] == "Настройки Zabbix"

    actions = core_labels.extra("actions")
    assert set(ACTIONS) <= set(actions)
    object_types = core_labels.extra("object_types")
    assert object_types["zabbix.settings"] == "настройки Zabbix"
    assert object_types["zabbix.event"] == "событие Zabbix"


# --- обратный шаг миграции --------------------------------------------------------------------------------------

def test_reverse_step_removes_unused_source_requester_and_settings():
    """Обратный шаг удаляет настройку и события, а свободные `Source`/`Requester` — тоже."""
    _event()
    _unseed()
    assert not ZabbixSettings.objects.exists()
    assert not ZabbixEvent.objects.exists()
    assert not model("servicedesk.Source").objects.filter(system_code="zabbix").exists()
    assert not model("servicedesk.Requester").objects.filter(email="zabbix@example.invalid").exists()


def test_reverse_step_keeps_source_and_requester_when_tickets_exist():
    """Обратный шаг не удаляет `Source`/`Requester`, пока на них есть заявки (`PROTECT`)."""
    source = model("servicedesk.Source").objects.get(system_code="zabbix")
    requester = model("servicedesk.Requester").objects.get(email="zabbix@example.invalid")
    queue = sd.make_queue(support_org.make_unit("Мониторинг"))
    ticket = sd.make_ticket(queue=queue, requester=requester, source=source)
    _event(ticket=ticket)
    _unseed()
    assert not ZabbixSettings.objects.exists() and not ZabbixEvent.objects.exists()
    assert model("servicedesk.Source").objects.filter(pk=source.pk).exists()
    assert model("servicedesk.Requester").objects.filter(pk=requester.pk).exists()