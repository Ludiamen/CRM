"""Страница «Поделиться записью ленты» (SPEC-028, FR-1113…FR-1117)."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_http_methods

from apps.core.views.common import flash, render_page
from apps.feed.services import share as share_service, visibility
from apps.feed.services.errors import FeedError
from apps.feed.views.posts import form_context


@login_required
@require_http_methods(["GET", "POST"])
def share_post(request, post_id: int):
    post = visibility.get_post(request.user, post_id)
    error = None
    if request.method == "POST":
        try:
            new_people = share_service.share(post, request.user, request.POST.getlist("to"))
        except FeedError as exc:
            error = exc
        else:
            flash(request, "Запись отправлена новым получателям." if new_people
                  else "Новых получателей нет: запись уже видна выбранным.")
            return HttpResponseRedirect(f"/feed/{post.pk}/")
    context = form_context(request.user, request.POST if request.method == "POST" else None)
    if request.method == "GET":
        context["form_pills"] = []
    context.update({"post": post, "error": error, "share_all": post.to_all})
    return render_page(request, "feed/share.html", context)