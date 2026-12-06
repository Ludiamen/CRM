"""Срез 029: границы модуля, каскады и обратимость (SPEC-029, FR-1136, NFR-829)."""
from pathlib import Path
from unittest import mock

import pytest

from apps.polls.models import Poll, PollBallot, PollOption, PollQuestion, PollVote
from apps.polls.services import create, vote
from tests import support

pytestmark = pytest.mark.django_db

APP = Path(__file__).resolve().parent.parent / "apps" / "polls"


def test_polls_do_not_import_other_modules():
    forbidden = ("apps.feed", "apps.tasks", "apps.org", "apps.servicedesk")
    offenders = []
    for path in APP.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if any(name in text for name in forbidden):
            offenders.append(path.name)
    assert offenders == [], offenders


def test_cascade_removes_questions_options_ballots_votes():
    author = support.make_employee()
    poll = create.create_poll(author, title="Каскад", anonymity="named",
                              questions=[{"text": "Вопрос", "options": ["А", "Б"]}])
    question = poll.questions.get()
    voter = support.make_employee()
    vote.vote(poll, voter, {question.pk: [question.options.first().pk]})
    assert PollBallot.objects.filter(poll=poll).exists()
    poll.delete()
    assert not PollQuestion.objects.filter(poll_id=poll.pk).exists()
    assert not PollOption.objects.filter(question__poll_id=poll.pk).exists()
    assert not PollBallot.objects.filter(poll_id=poll.pk).exists()
    assert not PollVote.objects.filter(question__poll_id=poll.pk).exists()


def test_migration_is_reversible():
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(None, ignore_no_migrations=True)
    migration = loader.disk_migrations[("polls", "0001_initial")]
    assert all(operation.reversible for operation in migration.operations)


def test_duplicate_ballot_race_branch():
    """NFR-825: гонка/повтор в ветке IntegrityError даёт отказ без частичных ответов."""
    author = support.make_employee()
    poll = create.create_poll(author, title="Гонка", anonymity="named",
                              questions=[{"text": "Вопрос", "options": ["А", "Б"]}])
    question = poll.questions.get()
    voter = support.make_employee()
    with mock.patch("apps.polls.services.vote.PollBallot.objects.create",
                    side_effect=__import__("django.db", fromlist=["IntegrityError"]).IntegrityError):
        with pytest.raises(vote.VoteError):
            vote.vote(poll, voter, {question.pk: [question.options.first().pk]})
    assert not PollVote.objects.filter(question=question).exists()
