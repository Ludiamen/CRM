"""Голосование в опросе (SPEC-029, FR-1128, FR-1130, NFR-825)."""
from django.db import IntegrityError, transaction

from apps.core.widgets import moscow_today
from apps.polls.models import PollBallot, PollVote


class VoteError(ValueError):
    def __init__(self, message: str, field: str = ""):
        super().__init__(message)
        self.field = field


def is_open(poll) -> bool:
    return poll.ends_at is None or moscow_today() <= poll.ends_at


def has_voted(poll, user) -> bool:
    return PollBallot.objects.filter(poll=poll, user=user).exists()


def vote(poll, user, answers: dict) -> PollBallot:
    """Записать одну попытку со всеми ответами; повтор и гонка — `VoteError`."""
    if not is_open(poll):
        raise VoteError("Опрос уже завершён.", "poll")
    questions = list(poll.questions.prefetch_related("options"))
    cleaned = {}
    for question in questions:
        chosen = [int(value) for value in (answers.get(question.pk) or answers.get(str(question.pk)) or ())
                  if str(value).isdigit()]
        allowed = {option.pk for option in question.options.all()}
        if not chosen or any(option not in allowed for option in chosen):
            raise VoteError("Ответьте на все вопросы.", f"question-{question.pk}")
        if len(set(chosen)) < 1 or (not question.multiple and len(set(chosen)) != 1):
            raise VoteError("Выберите один вариант." if not question.multiple else "Выберите вариант.",
                            f"question-{question.pk}")
        if question.multiple and len(set(chosen)) > len(allowed):
            raise VoteError("Слишком много вариантов.", f"question-{question.pk}")
        cleaned[question.pk] = sorted(set(chosen))
    try:
        with transaction.atomic():
            ballot = PollBallot.objects.create(poll=poll, user=user)
            rows = [PollVote(ballot=ballot, question_id=question_id, option_id=option_id)
                    for question_id, option_ids in cleaned.items() for option_id in option_ids]
            PollVote.objects.bulk_create(rows)
    except IntegrityError:
        raise VoteError("Вы уже голосовали в этом опросе.", "poll") from None
    return ballot