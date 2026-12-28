"""Создание опроса (SPEC-029, FR-1123…FR-1125, FR-1132)."""
from django.db import transaction

from apps.core.services import audit
from apps.core.widgets import moscow_today, parse_date
from apps.polls.models import Poll, PollOption, PollQuestion
from apps.polls.services import notifications

MAX_QUESTIONS = 10
MIN_OPTIONS = 2
MAX_OPTIONS = 10
TITLE_LIMIT = 200
QUESTION_LIMIT = 300
OPTION_LIMIT = 200


class PollError(ValueError):
    """Отказ создания опроса; `field` — поле формы."""

    def __init__(self, message: str, field: str = ""):
        super().__init__(message)
        self.field = field


def _text(value, limit: int, message: str, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise PollError(message, field)
    if len(text) > limit:
        raise PollError(f"Не длиннее {limit} знаков.", field)
    return text


def _ends(value):
    if value in (None, ""):
        return None
    day = value if hasattr(value, "isoformat") and not isinstance(value, str) else parse_date(str(value))
    if day is None:
        raise PollError("Дата окончания не распознана.", "ends_at")
    if day < moscow_today():
        raise PollError("Дата окончания уже прошла.", "ends_at")
    return day


def _questions(values) -> list[dict]:
    questions = list(values or ())
    if not questions:
        raise PollError("Добавьте хотя бы один вопрос.", "questions")
    if len(questions) > MAX_QUESTIONS:
        raise PollError(f"Вопросов не больше {MAX_QUESTIONS}.", "questions")
    cleaned = []
    for number, raw in enumerate(questions, 1):
        text = _text(raw.get("text"), QUESTION_LIMIT, f"Введите текст вопроса {number}.", f"question-{number}")
        options = []
        for option in raw.get("options", ()):
            feedback_item_id = None
            if isinstance(option, dict):
                feedback_item_id = option.get("feedback_item_id")
                linked = option.get("feedback_item")
                if feedback_item_id is None and linked is not None:
                    feedback_item_id = getattr(linked, "pk", linked)
                option = option.get("text")
            value = _text(option, OPTION_LIMIT, f"Введите вариант вопроса {number}.", f"option-{number}")
            if value.casefold() in {item["text"].casefold() for item in options}:
                raise PollError("Варианты не должны повторяться.", f"question-{number}")
            options.append({"text": value, "feedback_item_id": feedback_item_id})
        if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
            raise PollError(f"Вариантов от {MIN_OPTIONS} до {MAX_OPTIONS}.", f"question-{number}")
        cleaned.append({"text": text, "multiple": bool(raw.get("multiple")), "options": options})
    return cleaned


def create_poll(author, *, title, anonymity: str, ends_at=None, questions=()) -> Poll:
    """Проверить и создать опрос одной транзакцией; журнал без текстов."""
    name = _text(title, TITLE_LIMIT, "Введите название опроса.", "title")
    if anonymity not in Poll.Anonymity.values:
        raise PollError("Выберите режим анонимности.", "anonymity")
    end = _ends(ends_at)
    prepared = _questions(questions)
    with transaction.atomic():
        poll = Poll.objects.create(author=author, title=name, anonymity=anonymity, ends_at=end)
        for question_order, question in enumerate(prepared, 1):
            row = PollQuestion.objects.create(poll=poll, text=question["text"], multiple=question["multiple"],
                                             order=question_order)
            PollOption.objects.bulk_create([
                PollOption(question=row, text=option["text"], feedback_item_id=option["feedback_item_id"],
                           order=option_order)
                for option_order, option in enumerate(question["options"], 1)
            ])
        audit.record("poll.created", actor=author, object_type="polls.poll", object_id=poll.pk,
                     after={"title": poll.title, "anonymity": anonymity, "questions": len(prepared)})
    notifications.feedback_poll_started(poll, author)
    return poll
