"""T-16001/T-16005: страница «Встречи», маршрут и меню (FR-897, FR-942)."""
import pytest
from django.urls import resolve

from tests import support

pytestmark = pytest.mark.django_db


def test_meetings_page_is_available(client):
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    response = client.get("/meetings/")
    assert response.status_code == 200
    assert "Встречи" in response.content.decode()


def test_calendar_path_stays_with_working_calendar():
    assert resolve("/calendar/").view_name == "calendar"
    assert resolve("/meetings/").view_name == "calendar:index"


@pytest.mark.xfail(reason="этап 6: сетка месяца", strict=True)
def test_month_grid_query_budget(client, django_assert_num_queries):
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    with django_assert_num_queries(12):
        response = client.get("/meetings/?view=month")
    assert response.status_code == 200 and "Месяц" in response.content.decode()


def test_menu_has_vstrechi_and_keeps_working_calendar():
    from apps.calendar import menu as calendar_menu
    from apps.org import extensions as org_extensions

    our_items = calendar_menu.menu_items()
    assert [(item["title"], item["url"], item["order"]) for item in our_items] == [
        ("Встречи", "/meetings/", 3)]
    working = [item for item in org_extensions.menu_items() if item["title"] == "Календарь"]
    assert working and working[0]["url"] == "/calendar/"
