"""Срез 026, этап 5: схема структуры (SPEC-026, FR-1054…FR-1058)."""
import json
import re
import time
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.org.models import Membership, Unit
from apps.org.services import schema
from tests import support, support_org

pytestmark = pytest.mark.django_db


def _tree():
    root = support_org.root_unit()
    name = f"Отдел {uuid.uuid4().hex[:6]}"
    unit = support_org.make_unit(name)
    child = support_org.make_unit(f"Команда {uuid.uuid4().hex[:6]}", kind="team", parent=unit)
    return root, unit, child


def test_schema_access_and_no_edit_buttons():
    _root, unit, _child = _tree()
    viewer = support.make_with_permissions("staff.view")
    support_org.make_member(viewer, unit)
    client = support.make_client()
    support.login(client, viewer)
    response = client.get("/structure/schema/")
    assert response.status_code == 200
    body = response.content.decode()
    assert f'data-unit="{unit.pk}"' in body
    assert "Создать" not in body and "Удалить" not in body

    outsider = support.make_employee()
    client = support.make_client()
    support.login(client, outsider)
    assert client.get("/structure/schema/").status_code == 403


def test_cards_lines_heads_and_counts():
    _root, unit, child = _tree()
    head = support.make_employee(full_name="Руководитель Один")
    deputy = support.make_employee(full_name="Заместитель Один")
    member = support.make_employee(full_name="Сотрудник Один")
    support_org.make_member(head, unit, mark="head")
    support_org.make_member(deputy, unit, mark="deputy")
    support_org.make_member(member, unit)
    support_org.make_member(member, child)
    data = schema.build()
    cards = {card["unit"].pk: card for card in data["cards"]}
    assert cards[unit.pk]["heads"] == ["Руководитель Один"]
    assert cards[unit.pk]["deputies"] == ["Заместитель Один"]
    assert cards[unit.pk]["member_count"] == 3
    assert (cards[unit.pk]["dept_count"], cards[unit.pk]["team_count"]) == (0, 1)
    assert any(line["x1"] for line in data["lines"])
    assert any(person["name"] == "Сотрудник Один" for person in data["people"])


def test_search_data_and_no_js_fallback():
    _root, unit, _child = _tree()
    person = support.make_employee(full_name="Иванов Иван")
    support_org.make_member(person, unit)
    viewer = support.make_with_permissions("staff.view")
    client = support.make_client()
    support.login(client, viewer)
    body = client.get("/structure/schema/").content.decode()
    people = json.loads(re.search(r'<script id="schema-people" type="application/json">(.*?)</script>', body, re.S).group(1))
    assert any(person["name"] == "Иванов Иван" for person in people)
    assert "Для масштаба и поиска нужен JavaScript" in body
    assert "org/schema.css" in body and "org/schema.js" in body
    assert "schema-viewport" in body


def test_schema_query_budget_500_2000():
    root = support_org.root_unit()
    names = [f"Узел {index}-{uuid.uuid4().hex[:4]}" for index in range(500)]
    units = Unit.objects.bulk_create([
        Unit(kind="department", name=name, name_key=name.lower(), parent=root, depth=1, path="")
        for name in names
    ])
    User = get_user_model()
    users = User.objects.bulk_create([
        User(email=f"schema-{index}@example.com", full_name=f"Сотрудник {index}", state="active")
        for index in range(2000)
    ])
    Membership.objects.bulk_create([
        Membership(user=users[index % len(users)], unit=units[index % len(units)],
                   created_by=users[index % len(users)])
        for index in range(2000)
    ])
    started = time.perf_counter()
    with CaptureQueriesContext(connection) as captured:
        data = schema.build()
    elapsed = time.perf_counter() - started
    assert len(data["cards"]) >= 500
    assert len(captured.captured_queries) <= 2
    assert elapsed < 2.0, f"схема строилась {elapsed:.3f} с"
    admin = support.make_admin()
    client = support.make_client()
    support.login(client, admin)
    response = client.get("/structure/schema/")
    assert response.status_code == 200
    assert len(response.content) <= 1_500_000