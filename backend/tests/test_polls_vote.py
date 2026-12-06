"""Срез 029: голосование (SPEC-029, FR-1128, FR-1130, NFR-825)."""
import datetime

import pytest
from django.utils import timezone

from apps.polls.services import create, vote
from tests import support

pytestmark = pytest.mark.django_db


def _poll(multiple=False, ends_at=None):
    author = support.make_employee(full_name="Автор Голосования")
    poll = create.create_poll(author, title="Голосование", anonymity="named", ends_at=ends_at, questions=[
        {"text": "Один", "options": ["А", "Б"]},
        {"text": "Много", "multiple": multiple, "options": ["В", "Г", "Д"]},
    ])
    first, second = list(poll.questions.all())
    return poll, first, second


def test_vote_all_questions_and_second_attempt_refused():
    poll, first, second = _poll()
    user = support.make_employee()
    ballot = vote.vote(poll, user, {first.pk: [first.options.first().pk],
                                    second.pk: [second.options.first().pk]})
    assert ballot.votes.count() == 2 and vote.has_voted(poll, user)
    with pytest.raises(vote.VoteError):
        vote.vote(poll, user, {first.pk: [first.options.first().pk],
                               second.pk: [second.options.first().pk]})


def test_missing_foreign_and_multiple_validation():
    poll, first, second = _poll(multiple=False)
    user = support.make_employee()
    with pytest.raises(vote.VoteError):
        vote.vote(poll, user, {first.pk: [first.options.first().pk]})
    with pytest.raises(vote.VoteError):
        vote.vote(poll, user, {first.pk: [second.options.first().pk],
                               second.pk: [second.options.first().pk]})
    with pytest.raises(vote.VoteError):
        vote.vote(poll, user, {first.pk: [first.options.first().pk, first.options.last().pk],
                               second.pk: [second.options.first().pk]})
    multi_poll, q1, q2 = _poll(multiple=True)
    other = support.make_employee()
    assert vote.vote(multi_poll, other, {q1.pk: [q1.options.first().pk],
                                         q2.pk: [q2.options.first().pk, q2.options.last().pk]}).votes.count() == 3


def test_closed_poll_refused():
    poll, first, second = _poll()
    poll.ends_at = timezone.localdate() - datetime.timedelta(days=1)
    poll.save(update_fields=["ends_at"])
    with pytest.raises(vote.VoteError):
        vote.vote(poll, support.make_employee(), {first.pk: [first.options.first().pk],
                                                  second.pk: [second.options.first().pk]})