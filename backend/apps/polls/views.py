"""Страницы опросов (SPEC-029): список, создание, опрос и голосование."""
import re

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.widgets import moscow_today
from apps.core.views.common import flash, render_page
from apps.polls.models import Poll
from apps.polls.services import create, listing, results as result_service, vote
from apps.core.services import permissions
from apps.core.services.permissions import require_any_permission, require_permission

QUESTION_KEY = re.compile(r"^q(\d+)_text$")


def _posted_questions(post) -> list[dict]:
    indexes = sorted({int(match.group(1)) for key in post.keys() if (match := QUESTION_KEY.match(key))})
    return [{
        "index": position,
        "text": post.get(f"q{index}_text", ""),
        "multiple": post.get(f"q{index}_multiple") == "1",
        "options": post.getlist(f"q{index}_option"),
    } for position, index in enumerate(indexes)]


def _default_questions() -> list[dict]:
    return [{"index": 0, "text": "", "multiple": False, "options": ["", ""]}]


@login_required
@require_GET
def list_page(request):
    rows = listing.rows()
    today = moscow_today()
    for poll in rows:
        poll.open_now = poll.ends_at is None or today <= poll.ends_at
    return render_page(request, "polls/list.html", {"polls": rows,
        "can_create": permissions.has_any_permission(request.user, ("feed.moderate", "feedback.manage"))})


@require_any_permission("feed.moderate", "feedback.manage")
@require_http_methods(["GET", "POST"])
def new(request):
    error = None
    values = {"title": "", "anonymity": Poll.Anonymity.NAMED, "ends_at": ""}
    questions = _default_questions()
    if request.method == "POST":
        values = {"title": request.POST.get("title", ""), "anonymity": request.POST.get("anonymity", ""),
                  "ends_at": request.POST.get("ends_at", "")}
        questions = _posted_questions(request.POST) or _default_questions()
        try:
            poll = create.create_poll(request.user, title=values["title"], anonymity=values["anonymity"],
                                      ends_at=values["ends_at"], questions=questions)
        except create.PollError as exc:
            error = exc
        else:
            flash(request, "Опрос создан.")
            return HttpResponseRedirect(f"/polls/{poll.pk}/")
    return render_page(request, "polls/new.html", {
        "values": values, "questions": questions, "error": error,
        "anonymity_choices": Poll.Anonymity.choices,
        "picker_month": moscow_today().strftime("%Y-%m"),
    })

@login_required
@require_GET
def detail(request, poll_id: int):
    poll = get_object_or_404(Poll, pk=poll_id)
    voted = vote.has_voted(poll, request.user)
    open_now = vote.is_open(poll)
    rows = result_service.results(poll, request.user) if voted or not open_now else None
    return render_page(request, "polls/detail.html", {
        "poll": poll, "questions": list(poll.questions.prefetch_related("options__feedback_item")),
        "voted": voted, "open_now": open_now, "results": rows,
    })


@login_required
@require_POST
def cast_vote(request, poll_id: int):
    poll = get_object_or_404(Poll, pk=poll_id)
    answers = {question.pk: request.POST.getlist(f"q_{question.pk}") for question in poll.questions.all()}
    try:
        vote.vote(poll, request.user, answers)
    except vote.VoteError as exc:
        flash(request, str(exc), error=True)
    else:
        flash(request, "Голос учтён.")
    return HttpResponseRedirect(f"/polls/{poll.pk}/")
