"""Срез 029: результаты и список опросов (SPEC-029, FR-1126, FR-1129…FR-1131, NFR-824)."""
import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from apps.core.widgets import moscow_today

from apps.polls.services import create, listing, results, vote
from tests import support

pytestmark = pytest.mark.django_db


def _poll(anonymity="named"):
    author = support.make_employee(full_name="Автор Результатов")
    poll = create.create_poll(author, title="Результаты", anonymity=anonymity, questions=[
        {"text": "Вопрос", "options": ["Первый", "Второй"]},
    ])
    question = poll.questions.get()
    return poll, question


def _vote(poll, question, option, name):
    user = support.make_employee(full_name=name)
    vote.vote(poll, user, {question.pk: [option.pk]})
    return user


def test_named_results_counts_percent_and_names():
    poll, question = _poll("named")
    first, second = list(question.options.all())
    _vote(poll, question, first, "Первый Голос")
    _vote(poll, question, first, "Второй Голос")
    _vote(poll, question, second, "Третий Голос")
    rows = results.results(poll, support.make_employee())
    assert rows[0]["voters"] == 3
    assert [(row["count"], row["percent"]) for row in rows[0]["options"]] == [(2, 67), (1, 33)]
    assert rows[0]["options"][0]["names"] == ["Первый Голос", "Второй Голос"]


def test_anonymous_results_have_no_names():
    poll, question = _poll("anonymous")
    option = question.options.first()
    _vote(poll, question, option, "Скрытый Голос")
    rows = results.results(poll, support.make_employee())
    assert rows[0]["options"][0]["count"] == 1
    assert rows[0]["options"][0]["names"] == []
    assert "Скрытый Голос" not in str(rows)


def test_results_query_budget():
    poll, question = _poll("named")
    _vote(poll, question, question.options.first(), "Голосующий")
    with CaptureQueriesContext(connection) as captured:
        results.results(poll, support.make_employee())
    assert len(captured) <= 7  # постоянное число: вопросы, варианты, два агрегата, имена


def test_list_active_before_ended():
    author = support.make_employee()
    active = create.create_poll(author, title="Активный", anonymity="named", questions=[
        {"text": "В", "options": ["1", "2"]}])
    ended = create.create_poll(author, title="Завершённый", anonymity="named", questions=[
        {"text": "В", "options": ["1", "2"]}])
    ended.ends_at = moscow_today() - datetime.timedelta(days=1)
    ended.save(update_fields=["ends_at"])
    rows = listing.rows()
    assert [poll.pk for poll in rows][:2] == [active.pk, ended.pk]
    assert rows[0].question_count == 1