"""Срез 045: поддержка обращений, автор и сортировка (FR-1305)."""
import pytest

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _item_by(client, title="Идея", text="Текст"):
    response = client.post("/feedback/new/", {"kind": "idea", "title": title, "text": text, "links": ""})
    assert response.status_code == 302
    return model("feedback.FeedbackItem").objects.get(title=title)


def test_support_toggle_single_vote_and_counter():
    author, supporter = support.make_employee(full_name="Автор Идеи"), support.make_employee(full_name="Поддержавший")
    author_client = support.logged_in(author)
    item = _item_by(author_client)
    client = support.logged_in(supporter)
    response = client.post(f"/feedback/{item.pk}/support/")
    assert response.status_code == 302
    assert model("feedback.FeedbackSupport").objects.filter(item=item, user=supporter).count() == 1
    card = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Поддерживают: 1" in card and "Поддержавший" in card
    assert 'aria-pressed="true"' in card
    again = client.post(f"/feedback/{item.pk}/support/")
    assert again.status_code == 302
    assert model("feedback.FeedbackSupport").objects.filter(item=item, user=supporter).count() == 0
    card = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Поддерживают: 0" in card and 'aria-pressed="false"' in card


def test_author_cannot_support_own_item_and_button_hidden():
    author = support.make_employee(full_name="Автор Своего")
    client = support.logged_in(author)
    item = _item_by(client)
    card = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Своё обращение поддерживать нельзя" in card
    assert f'action="/feedback/{item.pk}/support/"' not in card
    assert client.post(f"/feedback/{item.pk}/support/").status_code == 403
    assert model("feedback.FeedbackSupport").objects.count() == 0


def test_support_sort_puts_most_supported_first():
    author = support.make_employee(full_name="Автор Списка")
    client = support.logged_in(author)
    first = _item_by(client, title="Первое предложение")
    second = _item_by(client, title="Второе предложение")
    for _ in range(2):
        voter = support.make_employee()
        support.logged_in(voter).post(f"/feedback/{second.pk}/support/")
    support.logged_in(support.make_employee()).post(f"/feedback/{first.pk}/support/")
    html = client.get("/feedback/?sort=support").content.decode()
    assert html.index("Второе предложение") < html.index("Первое предложение")
    by_date = client.get("/feedback/?sort=new").content.decode()
    assert by_date.index("Второе предложение") < by_date.index("Первое предложение")
