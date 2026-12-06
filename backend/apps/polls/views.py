"""Страницы опросов (SPEC-029): список, создание, опрос и голосование."""
import re

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.widgets import moscow_today
from apps.core.views.common import flash, render_page
from apps.polls.models import Poll
from apps.polls.services import create, listing, results, vote
from apps.core.services import permissions
from apps.core.services.permissions import require_permission

QUESTION_KEY = re.compile(r"^q(\d+)_text$")


def _posted_questions(post) -> list[dict]:
    indexes = sorted({int(match.group(1)) for key in post.keys() if (match := QUESTION_KEY.match(key))})
    return [{
        "text": post.get(f"q{index}_text", ""),
        "multiple": post.get(f"q{index}_multiple") == "1",
        "options": post.getlist(f"q{index}_option"),
    } for index in indexes]


def _default_questions() -> list[dict]:
    return [{"text": "", "multiple": False, "options": ["", ""]}]


@login_required
@require_GET
def list_page(request):
    rows = listing.rows()
    today = moscow_today()
    for poll in rows:
        poll.open_now = poll.ends_at is None or today <= poll.ends_at
    return render_page(request, "polls/list.html", {"polls": rows,
        "can_create": permissions.has_permission(request.user, "feed.moderate")})


@require_permission("feed.moderate")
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
    })