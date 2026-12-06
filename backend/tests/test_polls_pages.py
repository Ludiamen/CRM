"""Срез 029: страницы списка и создания (SPEC-029, FR-1124…FR-1126, FR-1133)."""
import pytest

from apps.polls.models import Poll
from tests import support

pytestmark = pytest.mark.django_db


def _moderator():
    return support.make_with_permissions("feed.moderate", full_name="Модератор Опросов")


def test_menu_and_list_empty():
    employee = support.make_employee()
    html = support.logged_in(employee).get("/me/").content.decode()
    assert 'href="/polls/"' in html and "Опросы" in html
    page = support.logged_in(employee).get("/polls/")
    assert page.status_code == 200
    assert "data-polls-empty" in page.content.decode()
    assert "data-polls-new" not in page.content.decode(), "кнопка создания видна без права"


def test_create_page_permission_and_success():
    employee = support.make_employee()
    assert support.logged_in(employee).get("/polls/new/").status_code == 403
    moderator = _moderator()
    client = support.logged_in(moderator)
    assert client.get("/polls/new/").status_code == 200
    response = client.post("/polls/new/", {
        "title": "Опрос страницы", "anonymity": "named", "ends_at": "",
        "q0_text": "Первый", "q0_option": ["А", "Б"],
        "q1_text": "Второй", "q1_multiple": "1", "q1_option": ["В", "Г", "Д"],
    })
    assert response.status_code == 302
    poll = Poll.objects.get(title="Опрос страницы")
    assert poll.questions.count() == 2
    assert list(poll.questions.get(order=2).options.values_list("text", flat=True)) == ["В", "Г", "Д"]
    listing = client.get("/polls/").content.decode()
    assert "Опрос страницы" in listing and "data-polls-new" in listing


def test_create_errors_keep_input():
    moderator = _moderator()
    client = support.logged_in(moderator)
    response = client.post("/polls/new/", {"title": "", "anonymity": "named", "q0_text": "В", "q0_option": ["1", "2"]})
    assert response.status_code == 200
    body = response.content.decode()
    assert "Введите название" in body and "Вопрос" in body
    assert Poll.objects.count() == 0



def test_list_active_before_ended_and_journal():
    """FR-1126/1132: активные выше завершённых; создание пишет журнал без текстов."""
    import datetime
    from apps.core.widgets import moscow_today

    moderator = _moderator()
    client = support.logged_in(moderator)
    client.post("/polls/new/", {"title": "Активный список", "anonymity": "named",
                                "q0_text": "В", "q0_option": ["1", "2"]})
    client.post("/polls/new/", {"title": "Завершённый список", "anonymity": "named",
                                "q0_text": "В", "q0_option": ["1", "2"]})
    ended = Poll.objects.get(title="Завершённый список")
    ended.ends_at = moscow_today() - datetime.timedelta(days=1)
    ended.save(update_fields=["ends_at"])
    html = client.get("/polls/").content.decode()
    assert html.index("Активный список") < html.index("Завершённый список")
    assert 'data-state="open"' in html and 'data-state="ended"' in html
    event = support.model("core.AuditEvent").objects.filter(action="poll.created").first()
    assert event and "В" not in str(event.after)


def test_new_page_has_portal_date_widget():
    """FR-1135: дата окончания — портальный виджет с выбором даты, а не нативное поле."""
    moderator = _moderator()
    html = support.logged_in(moderator).get("/polls/new/").content.decode()
    assert "data-datefield-input" in html and "data-datefield-open" in html
    assert 'type="date"' not in html
    assert html.count('name="q0_option"') == 2

