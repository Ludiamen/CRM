"""Срез 045: опросы по предложениям и совместимость polls (FR-1308, FR-1309, FR-1312)."""
import pytest

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _item(author_client, title):
    response = author_client.post("/feedback/new/", {"kind": "idea", "title": title, "text": f"Текст {title}",
                                                     "links": ""})
    assert response.status_code == 302
    return model("feedback.FeedbackItem").objects.get(title=title)


def _items():
    client = support.logged_in(support.make_employee())
    return [_item(client, "Идея А"), _item(client, "Идея Б"), _item(client, "Идея В")]


def test_poll_form_requires_feedback_manage_and_two_to_ten_items():
    employee = support.make_employee()
    items = _items()
    assert support.logged_in(employee).get(f"/feedback/polls/new/?ids={items[0].pk}&ids={items[1].pk}").status_code == 403
    manager = support.logged_in(support.make_with_permissions("feedback.manage"))
    for query in (f"ids={items[0].pk}", "", "ids=999998&ids=999999",
                  "&".join(f"ids={n}" for n in range(1, 12))):
        response = manager.get(f"/feedback/polls/new/?{query}" if query else "/feedback/polls/new/")
        assert response.status_code == 200
        assert "data-feedback-poll-error" in response.content.decode(), query
    ok = manager.get(f"/feedback/polls/new/?ids={items[0].pk}&ids={items[1].pk}")
    assert ok.status_code == 200
    html = ok.content.decode()
    assert "data-feedback-poll-form" in html
    assert "Идея А" in html and "Идея Б" in html and "Идея В" not in html


def test_create_poll_from_items_links_options_and_results_show_links():
    items = _items()
    manager = support.logged_in(support.make_with_permissions("feedback.manage"))
    response = manager.post("/feedback/polls/new/", {
        "ids": [items[0].pk, items[1].pk], "title": "Что развивать в 2027",
        "anonymity": "named", "ends_at": "", "question_text": "Какие предложения развивать?",
        "option": ["Идея А (уточнено)", "Идея Б"],
    })
    assert response.status_code == 302
    poll = model("polls.Poll").objects.get(title="Что развивать в 2027")
    assert response["Location"] == f"/polls/{poll.pk}/"
    assert poll.questions.count() == 1
    options = list(poll.questions.get().options.order_by("order"))
    assert [option.text for option in options] == ["Идея А (уточнено)", "Идея Б"]
    assert [option.feedback_item_id for option in options] == [items[0].pk, items[1].pk]
    page = manager.get(f"/polls/{poll.pk}/")
    html = page.content.decode()
    assert f'href="/feedback/{items[0].pk}/"' in html and f'href="/feedback/{items[1].pk}/"' in html
    vote = manager.post(f"/polls/{poll.pk}/vote/", {f"q_{poll.questions.get().pk}": [options[0].pk]})
    assert vote.status_code == 302
    results = manager.get(f"/polls/{poll.pk}/").content.decode()
    assert "100%" in results and f'href="/feedback/{items[0].pk}/"' in results
    card = manager.get(f"/feedback/{items[0].pk}/").content.decode()
    assert f'href="/polls/{poll.pk}/"' in card and "Что развивать в 2027" in card


def test_poll_creation_errors_keep_form_and_do_not_create():
    items = _items()
    manager = support.logged_in(support.make_with_permissions("feedback.manage"))
    bad = manager.post("/feedback/polls/new/", {"ids": [items[0].pk], "title": "Мало",
                                                "anonymity": "named", "question_text": "Вопрос"})
    assert bad.status_code == 200 and "data-feedback-poll-error" in bad.content.decode()
    empty_title = manager.post("/feedback/polls/new/", {
        "ids": [items[0].pk, items[1].pk], "title": "", "anonymity": "named",
        "question_text": "Вопрос", "option": ["А", "Б"]})
    assert empty_title.status_code == 200 and "data-feedback-poll-error" in empty_title.content.decode()
    assert model("polls.Poll").objects.count() == 0


def test_feedback_manage_opens_polls_new_and_manual_polls_still_work():
    manager = support.logged_in(support.make_with_permissions("feedback.manage"))
    assert manager.get("/polls/new/").status_code == 200
    created = manager.post("/polls/new/", {"title": "Ручной опрос", "anonymity": "named", "ends_at": "",
                                           "q0_text": "Вопрос", "q0_option": ["А", "Б"]})
    assert created.status_code == 302
    poll = model("polls.Poll").objects.get(title="Ручной опрос")
    assert list(poll.questions.get().options.values_list("feedback_item_id", flat=True)) == [None, None]
    employee = support.logged_in(support.make_employee())
    assert employee.get("/polls/new/").status_code == 403
    moderator = support.logged_in(support.make_with_permissions("feed.moderate"))
    assert moderator.get("/polls/new/").status_code == 200
    listing = support.logged_in(employee).get("/polls/").content.decode()
    assert "Ручной опрос" in listing


def test_deleting_feedback_item_keeps_poll_option_text_and_null_link():
    items = _items()
    manager = support.logged_in(support.make_with_permissions("feedback.manage"))
    manager.post("/feedback/polls/new/", {
        "ids": [items[0].pk, items[1].pk], "title": "Опрос с удалением", "anonymity": "named",
        "question_text": "Вопрос", "option": ["А", "Б"]})
    poll = model("polls.Poll").objects.get(title="Опрос с удалением")
    items[0].delete()
    option = poll.questions.get().options.order_by("order").first()
    assert option.text == "А" and option.feedback_item_id is None
