"""Срез 029: страница опроса, голосование и результаты (SPEC-029, FR-1127…FR-1131)."""
import datetime

import pytest
from apps.core.widgets import moscow_today

from apps.polls.models import PollBallot
from apps.polls.services import create
from tests import support

pytestmark = pytest.mark.django_db


def _poll(anonymity="named"):
    author = support.make_employee(full_name="Автор Страницы")
    poll = create.create_poll(author, title="Опрос страницы", anonymity=anonymity, questions=[
        {"text": "Выберите", "options": ["Первый", "Второй"]},
    ])
    return poll, poll.questions.get()


def test_detail_before_vote_and_vote_results():
    poll, question = _poll("named")
    voter = support.make_employee(full_name="Голосующий Страницы")
    client = support.logged_in(voter)
    page = client.get(f"/polls/{poll.pk}/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "data-poll-vote" in html and "data-poll-results" not in html
    option = question.options.first()
    response = client.post(f"/polls/{poll.pk}/vote/", {f"q_{question.pk}": [str(option.pk)]})
    assert response.status_code == 302
    assert PollBallot.objects.filter(poll=poll, user=voter).exists()
    result = client.get(f"/polls/{poll.pk}/").content.decode()
    assert "data-poll-results" in result and "1 · 100%" in result
    assert "Голосующий Страницы" in result


def test_anonymous_hides_names_and_missing_answer_refused():
    poll, question = _poll("anonymous")
    voter = support.make_employee(full_name="Скрытый Страницы")
    client = support.logged_in(voter)
    response = client.post(f"/polls/{poll.pk}/vote/", {})
    assert response.status_code == 302
    assert not PollBallot.objects.filter(poll=poll, user=voter).exists()
    client.post(f"/polls/{poll.pk}/vote/", {f"q_{question.pk}": [str(question.options.first().pk)]})
    result = client.get(f"/polls/{poll.pk}/").content.decode()
    section = result.split("data-poll-results", 1)[1]
    assert "Скрытый Страницы" not in section and "1 · 100%" in section


def test_ended_poll_shows_results_without_voting():
    poll, question = _poll("named")
    support.make_employee()
    poll.ends_at = moscow_today() - datetime.timedelta(days=1)
    poll.save(update_fields=["ends_at"])
    page = support.logged_in(support.make_employee()).get(f"/polls/{poll.pk}/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "data-poll-results" in html and "data-poll-vote" not in html
    assert "Ответили: 0" in html


def test_missing_poll_404_and_second_vote_refused():
    assert support.logged_in(support.make_employee()).get("/polls/999999/").status_code == 404
    poll, question = _poll()
    voter = support.make_employee()
    client = support.logged_in(voter)
    option = str(question.options.first().pk)
    client.post(f"/polls/{poll.pk}/vote/", {f"q_{question.pk}": [option]})
    client.post(f"/polls/{poll.pk}/vote/", {f"q_{question.pk}": [option]})
    assert PollBallot.objects.filter(poll=poll, user=voter).count() == 1

