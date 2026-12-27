"""Страницы и действия раздела «Обратная связь» (SPEC-045)."""
import pathlib

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseNotFound, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.models import StoredFile
from apps.core.services import file_response
from apps.core.services.permissions import has_permission, require_permission
from apps.core.views.common import flash, render_page
from apps.core.widgets import moscow_today
from apps.feedback import forms
from apps.feedback.models import FeedbackAttachment, FeedbackComment, FeedbackItem
from apps.feedback.services import comments, files, items, links, polls as poll_service, support
from apps.feedback.services.errors import FeedbackError

PAGE_SIZE = 20
_THUMB_TYPES = {".jpg": "image/jpeg", ".webp": "image/webp"}
_IMAGE_FORMATS = {"image/png": "png", "image/jpeg": "jpeg", "image/webp": "webp"}


def _deny_guest(request):
    if getattr(request.user, "kind", None) == "guest":
        raise PermissionDenied


def _decorate(rows, user):
    result = []
    for item in rows:
        supports = list(item.supports.all())
        item.supports_list = supports
        item.supports_count = getattr(item, "support_count", len(supports))
        item.supported_by_me = any(row.user_id == user.pk for row in supports)
        item.can_edit = item.author_id == user.pk and item.status == FeedbackItem.Status.NEW
        result.append(item)
    return result


@login_required
@require_GET
def list_page(request):
    _deny_guest(request)
    rows = (FeedbackItem.objects.select_related("author")
            .annotate(support_count=Count("supports", distinct=True))
            .prefetch_related("supports__user", "attachments__file", "links", "poll_options__question__poll"))
    status = request.GET.get("status", "")
    if status in FeedbackItem.Status.values:
        rows = rows.filter(status=status)
    mine = request.GET.get("mine") == "1"
    if mine:
        rows = rows.filter(author=request.user)
    author = request.GET.get("author", "").strip()
    if author.isdigit():
        rows = rows.filter(author_id=int(author))
    query = request.GET.get("q", "").strip()
    if query:
        rows = rows.filter(Q(title__icontains=query) | Q(text__icontains=query)
                           | Q(author__full_name__icontains=query))
    sort = request.GET.get("sort", "support")
    if sort == "new":
        rows = rows.order_by("-created_at", "-pk")
    elif sort == "rank":
        rows = rows.order_by("rank", "pk")
    else:
        sort = "support"
        rows = rows.order_by("-support_count", "-created_at", "-pk")
    page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get("page"))
    page_items = _decorate(page.object_list, request.user)
    return render_page(request, "feedback/list.html", {
        "items": page_items, "page_obj": page, "statuses": FeedbackItem.Status.choices,
        "kinds": dict(FeedbackItem.Kind.choices), "sorts": forms.SORTS,
        "filters": {"status": status if status in FeedbackItem.Status.values else "", "mine": mine,
                    "author": author, "q": query, "sort": sort},
        "can_manage": has_permission(request.user, "feedback.manage"),
    })


def _card_response(request, item, *, comment_error=None, comment_text="", edit_comment_id=None,
                   edit_text=""):
    item = get_object_or_404(
        FeedbackItem.objects.select_related("author").prefetch_related(
            "links", "attachments__file", "supports__user", "poll_options__question__poll",
            "comments__author"),
        pk=item.pk)
    _decorate([item], request.user)
    return render_page(request, "feedback/item.html", {
        "item": item, "can_edit": item.can_edit,
        "can_manage": has_permission(request.user, "feedback.manage"),
        "kind_label": item.get_kind_display(), "status_label": item.get_status_display(),
        "comments": item.comments.all(), "comment_error": comment_error, "comment_text": comment_text,
        "edit_comment_id": edit_comment_id, "edit_text": edit_text,
    })


@login_required
@require_GET
def card(request, item_id):
    _deny_guest(request)
    return _card_response(request, get_object_or_404(FeedbackItem, pk=item_id))


def _form_context(request, item, values, error=None):
    return {
        "item": item, "values": values, "error": error, "kinds": forms.KINDS,
        "action": f"/feedback/{item.pk}/edit/" if item else "/feedback/new/",
    }


@login_required
@require_http_methods(["GET", "POST"])
def new_item(request):
    _deny_guest(request)
    if request.method == "GET":
        values = forms.blank_values()
        page = request.GET.get("page") or request.GET.get("url") or ""
        values["links"] = forms.initial_page_link(page, request.get_host())
        return render_page(request, "feedback/form.html", _form_context(request, None, values))
    values = forms.values_from_post(request.POST)
    try:
        item = items.create_item(request.user, request.POST, request.FILES.getlist("files"),
                                 host=request.get_host())
    except FeedbackError as exc:
        return render_page(request, "feedback/form.html", _form_context(request, None, values, exc), status=200)
    flash(request, "Обращение создано.")
    return HttpResponseRedirect(f"/feedback/{item.pk}/")


@login_required
@require_http_methods(["GET", "POST"])
def edit_item(request, item_id):
    _deny_guest(request)
    item = get_object_or_404(FeedbackItem, pk=item_id)
    if item.author_id != request.user.pk or item.status != FeedbackItem.Status.NEW:
        raise PermissionDenied
    if request.method == "GET":
        return render_page(request, "feedback/form.html", _form_context(request, item, forms.values_from_item(item)))
    values = forms.values_from_post(request.POST)
    try:
        item = items.update_item(request.user, item, request.POST, request.FILES.getlist("files"),
                                 host=request.get_host())
    except FeedbackError as exc:
        return render_page(request, "feedback/form.html", _form_context(request, item, values, exc), status=200)
    except PermissionDenied:
        raise
    flash(request, "Обращение изменено.")
    return HttpResponseRedirect(f"/feedback/{item.pk}/")


@login_required
@require_POST
def support_item(request, item_id):
    _deny_guest(request)
    item = get_object_or_404(FeedbackItem, pk=item_id)
    try:
        supported = support.toggle(request.user, item)
    except FeedbackError as exc:
        if exc.code == "own_support":
            raise PermissionDenied(str(exc)) from None
        raise
    flash(request, "Поддержано." if supported else "Поддержка снята.")
    return HttpResponseRedirect(f"/feedback/{item.pk}/")


@login_required
@require_GET
def file_download(request, item_id, attachment_id):
    _deny_guest(request)
    attachment = get_object_or_404(
        FeedbackAttachment.objects.select_related("file", "item"), pk=attachment_id, item_id=item_id)
    stored = attachment.file
    if stored.status != StoredFile.Status.CLEAN:
        return HttpResponseNotFound("Файл недоступен.")
    image_format = _IMAGE_FORMATS.get(stored.content_type, "")
    if image_format:
        return file_response.inline_image(stored, image_format)
    return file_response.download(stored, attachment.name)


@login_required
@require_GET
def file_thumb(request, item_id, attachment_id):
    _deny_guest(request)
    attachment = get_object_or_404(
        FeedbackAttachment.objects.select_related("file", "item"), pk=attachment_id, item_id=item_id)
    if attachment.file.status != StoredFile.Status.CLEAN or not attachment.thumb:
        raise Http404
    name = pathlib.PurePosixPath(attachment.thumb).name
    content_type = _THUMB_TYPES.get(pathlib.PurePosixPath(name).suffix, "application/octet-stream")
    response = HttpResponse(b"", content_type=content_type)
    response["X-Accel-Redirect"] = f"/protected/attachments/thumbs/{name}"
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response


@login_required
@require_POST
def comment_add(request, item_id):
    _deny_guest(request)
    item = get_object_or_404(FeedbackItem, pk=item_id)
    text = request.POST.get("text", "")
    try:
        comment = comments.add(request.user, item, text)
    except FeedbackError as exc:
        return _card_response(request, item, comment_error=exc, comment_text=text)
    return HttpResponseRedirect(f"/feedback/{item.pk}/#feedback-comment-{comment.pk}")


@login_required
@require_POST
def comment_edit(request, comment_id):
    _deny_guest(request)
    comment = get_object_or_404(FeedbackComment.objects.select_related("item"), pk=comment_id)
    text = request.POST.get("text", "")
    try:
        comments.edit(request.user, comment, text)
    except FeedbackError as exc:
        return _card_response(request, comment.item, comment_error=exc,
                              edit_comment_id=comment.pk, edit_text=text)
    return HttpResponseRedirect(f"/feedback/{comment.item_id}/#feedback-comment-{comment.pk}")


@login_required
@require_POST
def comment_delete(request, comment_id):
    _deny_guest(request)
    comment = get_object_or_404(FeedbackComment.objects.select_related("item"), pk=comment_id)
    comments.remove(request.user, comment)
    return HttpResponseRedirect(f"/feedback/{comment.item_id}/#feedback-comment-{comment.pk}")


@require_permission("feedback.manage")
@require_GET
def backlog(request):
    _deny_guest(request)
    rows = (FeedbackItem.objects.select_related("author")
            .annotate(support_count=Count("supports", distinct=True))
            .prefetch_related("supports__user", "attachments__file", "links"))
    status = request.GET.get("status", "")
    if status in FeedbackItem.Status.values:
        rows = rows.filter(status=status)
    release = request.GET.get("release", "").strip()
    if release:
        rows = rows.filter(release_label__icontains=release)
    rows = list(rows.order_by("rank", "pk"))
    for item in rows:
        _decorate([item], request.user)
    groups = []
    for value, label in FeedbackItem.Status.choices:
        members = [item for item in rows if item.status == value]
        if members:
            groups.append({"value": value, "label": label, "items": members})
    return render_page(request, "feedback/backlog.html", {
        "groups": groups, "total": len(rows), "statuses": FeedbackItem.Status.choices,
        "filters": {"status": status if status in FeedbackItem.Status.values else "", "release": release},
    })


@require_permission("feedback.manage")
@require_POST
def moderate_item(request, item_id):
    _deny_guest(request)
    item = get_object_or_404(FeedbackItem, pk=item_id)
    try:
        items.moderate_item(request.user, item, request.POST.get("status", ""),
                            request.POST.get("release_label", ""))
    except FeedbackError as exc:
        flash(request, str(exc), error=True)
    else:
        flash(request, "Обращение обновлено.")
    return HttpResponseRedirect("/feedback/backlog/")


@require_permission("feedback.manage")
@require_POST
def move_item(request, item_id):
    _deny_guest(request)
    item = get_object_or_404(FeedbackItem, pk=item_id)
    try:
        items.move_item(request.user, item, request.POST.get("direction", ""))
    except FeedbackError as exc:
        flash(request, str(exc), error=True)
    return HttpResponseRedirect("/feedback/backlog/")


@require_permission("feedback.manage")
@require_http_methods(["GET", "POST"])
def new_poll(request):
    _deny_guest(request)
    if request.method == "GET":
        try:
            selected = poll_service.selected_items(request.GET.getlist("ids"))
        except FeedbackError as exc:
            return render_page(request, "feedback/poll_form.html", {
                "items": [], "options": [], "title": "", "anonymity": "named", "ends_at": "",
                "question_text": poll_service.DEFAULT_QUESTION, "error": exc,
                "anonymity_choices": poll_service.poll_create.Poll.Anonymity.choices,
                "picker_month": moscow_today().strftime("%Y-%m"),
            }, status=200)
        return render_page(request, "feedback/poll_form.html", {
            "items": selected, "options": [item.title for item in selected], "title": "",
            "anonymity": "named", "ends_at": "", "question_text": poll_service.DEFAULT_QUESTION,
            "error": None,
            "anonymity_choices": poll_service.poll_create.Poll.Anonymity.choices,
            "picker_month": moscow_today().strftime("%Y-%m"),
        })
    try:
        selected = poll_service.selected_items(request.POST.getlist("ids"))
        question_text = request.POST.get("question_text", "")
        option_texts = request.POST.getlist("option")
        poll = poll_service.create_from_items(
            request.user, values=request.POST.getlist("ids"),
            title=request.POST.get("title", ""), anonymity=request.POST.get("anonymity", ""),
            ends_at=request.POST.get("ends_at", ""), question_text=question_text,
            option_texts=option_texts)
    except (FeedbackError, poll_service.poll_create.PollError) as exc:
        try:
            selected = poll_service.selected_items(request.POST.getlist("ids"))
        except FeedbackError:
            selected = []
        options = request.POST.getlist("option") or [item.title for item in selected]
        return render_page(request, "feedback/poll_form.html", {
            "items": selected, "options": options, "title": request.POST.get("title", ""),
            "anonymity": request.POST.get("anonymity", "named"), "ends_at": request.POST.get("ends_at", ""),
            "question_text": request.POST.get("question_text", poll_service.DEFAULT_QUESTION),
            "error": exc, "anonymity_choices": poll_service.poll_create.Poll.Anonymity.choices,
            "picker_month": moscow_today().strftime("%Y-%m"),
        }, status=200)
    flash(request, "Опрос создан.")
    return HttpResponseRedirect(f"/polls/{poll.pk}/")
