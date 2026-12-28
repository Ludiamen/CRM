"""Срез 047: уведомления о старте опроса по предложениям (FR-1322…1326, NFR-914…915)."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _item(author, title, text="Текст предложения"):
    response = support.logged_in(author).post("/feedback/new/", {
        "kind": "idea", "title": title, "text": text, "links": ""})
    assert response.status_code == 302
    return model("feedback.FeedbackItem").objects.get(title=title)


def _create_from_items(manager_client, items, *, title="Опрос по предложениям", options=None):
    return manager_client.post("/feedback/polls/new/", {
        "ids": [item.pk for item in items], "title": title, "anonymity": "named", "ends_at": "",
        "question_text": "Какие предложения развивать?",
        "option": options or [item.title for item in items],
    })


def _manual_poll(manager_client, title="Ручной опрос"):
    response = manager_client.post("/polls/new/", {
        "title": title, "anonymity": "named", "ends_at": "",
        "q0_text": "Вопрос", "q0_option": ["А", "Б"]})
    assert response.status_code == 302
    return model("polls.Poll").objects.get(title=title)


def test_catalog_has_feedback_started_kind():
    from apps.notify.services import kinds

    catalog = {kind.code: kind for kind in kinds.catalog()}
    kind = catalog["polls.feedback_started"]
    assert (kind.title, kind.module, kind.order) == ("Новый опрос по предложениям", "Опросы", 84)
    assert tuple(kind.default_channels) == ("portal",) and kind.channels is None
    assert kind.external_text == "Новый опрос по предложениям"
    assert len(kinds.catalog()) == 71


def test_poll_from_items_notifies_authors_and_moderators_once():
    author_a = support.make_employee()
    author_b = support.make_employee()
    manager = support.make_with_permissions("feedback.manage")
    other_manager = support.make_with_permissions("feedback.manage")
    items = [_item(author_a, "Идея А"), _item(author_b, "Идея Б")]
    poll = None
    response = _create_from_items(support.logged_in(manager), items)
    assert response.status_code == 302
    poll = model("polls.Poll").objects.get(title="Опрос по предложениям")
    notifications = model("notify.Notification").objects.filter(kind="polls.feedback_started")
    by_user = {}
    for note in notifications:
        by_user.setdefault(note.user_id, []).append(note)
    assert set(by_user) == {author_a.pk, author_b.pk, other_manager.pk}
    assert manager.pk not in by_user
    for user_id, notes in by_user.items():
        assert len(notes) == 1, user_id
        note = notes[0]
        assert note.text == "Новый опрос по предложениям"
        assert note.url == f"/polls/{poll.pk}/"
        assert note.object_ref == f"polls.poll:{poll.pk}"
        for secret in ("Идея А", "Идея Б", "Текст предложения", author_a.full_name, author_b.full_name):
            assert secret not in note.text + note.url + note.object_ref


def test_item_author_who_is_moderator_but_not_poll_author_gets_one_notification():
    author_moderator = support.make_with_permissions("feedback.manage")
    other_author = support.make_employee()
    actor = support.make_with_permissions("feedback.manage")
    items = [_item(author_moderator, "Идея модератора"), _item(other_author, "Идея сотрудника")]
    response = _create_from_items(support.logged_in(actor), items)
    assert response.status_code == 302
    notifications = model("notify.Notification").objects.filter(kind="polls.feedback_started")
    assert notifications.filter(user_id=author_moderator.pk).count() == 1
    assert notifications.filter(user_id=other_author.pk).count() == 1
    assert notifications.filter(user_id=actor.pk).count() == 0


def test_poll_author_who_is_also_moderator_and_item_author_is_not_notified_twice():
    author = support.make_with_permissions("feedback.manage")
    other = support.make_employee()
    items = [_item(author, "Идея автора"), _item(other, "Идея другого")]
    response = _create_from_items(support.logged_in(author), items)
    assert response.status_code == 302
    notifications = model("notify.Notification").objects.filter(kind="polls.feedback_started")
    assert notifications.filter(user_id=author.pk).count() == 0
    assert notifications.filter(user_id=other.pk).count() == 1


def test_manual_poll_and_failed_creation_do_not_notify():
    manager = support.make_with_permissions("feedback.manage")
    client = support.logged_in(manager)
    _manual_poll(client)
    assert model("notify.Notification").objects.filter(kind="polls.feedback_started").count() == 0
    author = support.make_employee()
    items = [_item(author, "Идея А"), _item(author, "Идея Б")]
    bad = _create_from_items(client, items, title="")
    assert bad.status_code == 200 and "data-feedback-poll-error" in bad.content.decode()
    assert model("notify.Notification").objects.filter(kind="polls.feedback_started").count() == 0


def test_notifications_do_not_expose_item_content_and_audit_unchanged():
    author = support.make_employee()
    manager = support.make_with_permissions("feedback.manage")
    items = [_item(author, "Секретное название", "Секретный текст")]
    second_author = support.make_employee()
    items.append(_item(second_author, "Второе название", "Второй текст"))
    response = _create_from_items(support.logged_in(manager), items)
    assert response.status_code == 302
    poll = model("polls.Poll").objects.get(title="Опрос по предложениям")
    notes = model("notify.Notification").objects.filter(kind="polls.feedback_started")
    assert notes.exists()
    for note in notes:
        for secret in ("Секретное название", "Секретный текст", "Второе название", "Второй текст",
                       author.full_name, second_author.full_name):
            assert secret not in note.text + note.url + note.object_ref
    event = model("core.AuditEvent").objects.filter(action="poll.created").order_by("-pk").first()
    assert event is not None
    assert set(event.after) == {"title", "anonymity", "questions"}


def test_author_query_count_constant_with_many_linked_items():
    authors = [support.make_employee() for _ in range(4)]
    items = [_item(author, f"Идея {index}") for index, author in enumerate(authors)]
    manager = support.make_with_permissions("feedback.manage")
    client = support.logged_in(manager)
    # один замер на создание опроса из двух обращений; число запросов авторов не растёт с числом вариантов
    from apps.polls.models import Poll
    from apps.polls.services import notifications
    poll_two = Poll.objects.create(author=manager, title="Два", anonymity="named")
    question = poll_two.questions.create(text="Вопрос", order=1)
    for index, item in enumerate(items[:2], 1):
        question.options.create(text=item.title, feedback_item=item, order=index)
    with CaptureQueriesContext(connection) as captured_two:
        notifications.feedback_poll_started(poll_two, manager)
    poll_four = Poll.objects.create(author=manager, title="Четыре", anonymity="named")
    question = poll_four.questions.create(text="Вопрос", order=1)
    for index, item in enumerate(items, 1):
        question.options.create(text=item.title, feedback_item=item, order=index)
    with CaptureQueriesContext(connection) as captured_four:
        notifications.feedback_poll_started(poll_four, manager)
    # авторы связанных обращений читаются одним запросом к обращению независимо от числа вариантов
    author_queries_two = [q["sql"] for q in captured_two.captured_queries if "feedback_feedbackitem" in q["sql"]]
    author_queries_four = [q["sql"] for q in captured_four.captured_queries if "feedback_feedbackitem" in q["sql"]]
    assert len(author_queries_two) == 1 and len(author_queries_four) == 1
    assert model("notify.Notification").objects.filter(object_ref=f"polls.poll:{poll_four.pk}").count() >= 3
    assert client.get(f"/polls/{poll_four.pk}/").status_code == 200
