"""Срез 029: создание опроса (SPEC-029, FR-1123…FR-1125, FR-1132)."""
import datetime

import pytest

from apps.polls.services import create
from tests import support

pytestmark = pytest.mark.django_db


def _questions():
    return [
        {"text": "Первый вопрос", "options": ["Да", "Нет"]},
        {"text": "Второй вопрос", "multiple": True, "options": ["Раз", "Два", "Три"]},
    ]


def test_create_poll_with_questions_and_audit():
    author = support.make_employee(full_name="Автор Опросов")
    poll = create.create_poll(author, title="Опрос недели", anonymity="named",
                              ends_at=datetime.date.today() + datetime.timedelta(days=3),
                              questions=_questions())
    assert poll.questions.count() == 2
    assert [q.options.count() for q in poll.questions.all()] == [2, 3]
    event = support.model("core.AuditEvent").objects.get(action="poll.created")
    assert event.after == {"title": "Опрос недели", "anonymity": "named", "questions": 2}
    assert "Первый вопрос" not in str(event.after)


def test_limits_and_errors():
    author = support.make_employee()
    with pytest.raises(create.PollError):
        create.create_poll(author, title="", anonymity="named", questions=_questions())
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="nope", questions=_questions())
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="named", questions=[])
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="named",
                           questions=[{"text": "Вопрос", "options": ["Один"]}])
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="named",
                           questions=[{"text": "Вопрос", "options": ["Да", "да"]}])
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="named",
                           questions=[{"text": "В", "options": ["1", "2"]}] * 11)
    with pytest.raises(create.PollError):
        create.create_poll(author, title="Опрос", anonymity="named",
                           ends_at=datetime.date.today() - datetime.timedelta(days=1),
                           questions=_questions())


def test_no_end_date_is_allowed():
    author = support.make_employee()
    poll = create.create_poll(author, title="Бессрочный", anonymity="anonymous", questions=_questions())
    assert poll.ends_at is None