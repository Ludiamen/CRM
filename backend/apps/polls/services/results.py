"""Результаты опроса (SPEC-029, FR-1129…FR-1131, NFR-824, NFR-826)."""
from django.db.models import Count

from apps.polls.models import PollVote


def results(poll, viewer) -> list[dict]:
    """Вопросы с вариантами, числами, процентами и (в именованном режиме) именами.

    Агрегаты двумя запросами на опрос; имена — третьим только в именованном
    режиме. В анонимном режиме имена не читаются вовсе.
    """
    questions = list(poll.questions.prefetch_related("options__feedback_item"))
    counts = {(row["question_id"], row["option_id"]): row["total"]
              for row in PollVote.objects.filter(question__poll=poll)
              .values("question_id", "option_id").annotate(total=Count("id"))}
    voters = {row["question_id"]: row["total"]
              for row in PollVote.objects.filter(question__poll=poll)
              .values("question_id").annotate(total=Count("ballot_id", distinct=True))}
    names = {}
    if poll.anonymity == poll.Anonymity.NAMED:
        for row in (PollVote.objects.filter(question__poll=poll)
                    .values("question_id", "option_id", "ballot__user__full_name")
                    .order_by("ballot__created_at", "ballot_id")):
            names.setdefault((row["question_id"], row["option_id"]), []).append(
                row["ballot__user__full_name"])
    result = []
    for question in questions:
        total = voters.get(question.pk, 0)
        options = []
        for option in question.options.all():
            number = counts.get((question.pk, option.pk), 0)
            options.append({
                "option": option,
                "count": number,
                "percent": round(number * 100 / total) if total else 0,
                "names": names.get((question.pk, option.pk), []),
            })
        result.append({"question": question, "voters": total, "options": options})
    return result