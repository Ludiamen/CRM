"""Публичная ссылка на свободное время и запись гостя (PLAN-041, T-41009; CAP-108)."""
import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.core.views.common import flash, render_page

from ..models import PublicBooking
from ..services import public_links
from ..services.errors import CalendarError


def _public_headers(response):
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex"
    return response


def _body(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


def _error(error: CalendarError):
    response = JsonResponse({"ok": False, "error": error.message}, status=400)
    return _public_headers(response)


@require_GET
def page(request):
    # shell.html — самостоятельный документ без данных портала: без RequestContext
    # и лишних SQL (NFR-899)
    return _public_headers(HttpResponse(render_to_string("calendar/public/shell.html")))


@csrf_exempt
@require_POST
def open_slots(request):
    data = _body(request)
    try:
        result = public_links.open_link(data.get("token", ""), request.client_ip or "")
    except CalendarError as error:
        return _error(error)
    return _public_headers(JsonResponse({"ok": True, **result}))


@csrf_exempt
@require_POST
def submit(request):
    data = _body(request)
    try:
        booking = public_links.submit(data.get("token", ""), start=data.get("start", ""),
                                      name=data.get("name", ""), email=data.get("email", ""),
                                      topic=data.get("topic", ""), ip=request.client_ip or "")
    except CalendarError as error:
        return _error(error)
    return _public_headers(JsonResponse({"ok": True, "id": booking.pk}))


@require_GET
def confirm_page(request):
    return _public_headers(HttpResponse(
        render_to_string("calendar/public/confirm.html", {"action": "confirm"})))


@require_GET
def cancel_page(request):
    return _public_headers(HttpResponse(
        render_to_string("calendar/public/confirm.html", {"action": "cancel"})))


@csrf_exempt
@require_POST
def confirm(request):
    data = _body(request)
    try:
        public_links.confirm(data.get("token", ""))
    except CalendarError as error:
        return _error(error)
    return _public_headers(JsonResponse({"ok": True, "message": "Запись подтверждена."}))


@csrf_exempt
@require_POST
def cancel(request):
    data = _body(request)
    try:
        public_links.cancel(data.get("token", ""))
    except CalendarError as error:
        return _error(error)
    return _public_headers(JsonResponse({"ok": True, "message": "Запись отменена."}))


@login_required
def manage(request):
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "create":
                _, token = public_links.create_link(request.user, days=request.POST.get("days") or 30)
                link = public_links.active_link(request.user)
                request.session["public_link_token"] = token
                flash(request, "Публичная ссылка создана.")
            elif action == "revoke":
                public_links.revoke_link(request.user)
                request.session.pop("public_link_token", None)
                flash(request, "Публичная ссылка отозвана.")
            elif action == "cancel":
                public_links.owner_booking_cancel(request.user, int(request.POST.get("booking") or 0))
                flash(request, "Запись отменена.")
        except (CalendarError, ValueError) as error:
            flash(request, getattr(error, "message", "Не удалось выполнить действие."), error=True)
        return redirect("/meetings/public-link/")
    link = public_links.active_link(request.user)
    bookings = list(PublicBooking.objects.filter(link__owner=request.user).select_related("event")
                    .order_by("-created_at")[:50])
    token = request.session.pop("public_link_token", "") if link else ""
    return render_page(request, "calendar/public/manage.html", {
        "link": link, "token": token, "bookings": bookings, "nav_active": "meetings"})


@login_required
def external_calendars(request):
    from ..services import external

    rows = external.ExternalCalendar.objects.filter(owner=request.user).order_by("pk")
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "create":
                external.create(request.user, url=request.POST.get("url") or "",
                                username=request.POST.get("username") or "",
                                password=request.POST.get("password") or "")
            elif action == "update":
                row = rows.filter(pk=int(request.POST.get("pk") or 0)).first()
                if row is None:
                    raise CalendarError("forbidden", "Календарь не найден.")
                external.update(request.user, row, url=request.POST.get("url") or None,
                                username=request.POST.get("username"),
                                password=request.POST.get("password") or None,
                                enabled=(request.POST.get("enabled") == "1"))
            elif action == "delete":
                row = rows.filter(pk=int(request.POST.get("pk") or 0)).first()
                if row is not None:
                    external.delete(request.user, row)
            elif action == "sync":
                row = rows.filter(pk=int(request.POST.get("pk") or 0)).first()
                if row is not None:
                    if not row.enabled:
                        raise CalendarError("disabled", "Календарь выключен.")
                    external.sync(row)
            flash(request, "Готово")
        except (CalendarError, ValueError) as exc:
            error = getattr(exc, "message", "Не удалось выполнить действие.")
            form_error = error
            return render_page(request, "calendar/external/list.html", {
                "rows": rows, "error": error, "nav_active": "meetings"})
        return redirect("/meetings/external/")
    return render_page(request, "calendar/external/list.html", {
        "rows": rows, "error": error, "nav_active": "meetings"})
