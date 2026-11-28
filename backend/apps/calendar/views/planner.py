"""Окно планировщика занятости (PLAN-016, T-16024)."""
from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils.dateparse import parse_datetime

from ..services import availability
from ..services.errors import CalendarError


@login_required
def planner(request):
    raw_users = [part for part in request.GET.get("users", "").split(",") if part.strip()]
    try:
        user_ids = [int(part) for part in raw_users]
    except ValueError:
        return JsonResponse({"error": "users"}, status=400)
    start = parse_datetime(request.GET.get("start", ""))
    end = parse_datetime(request.GET.get("end", ""))
    if start is None or end is None or start.tzinfo is None or end.tzinfo is None:
        return JsonResponse({"error": "window"}, status=400)
    try:
        intervals = availability.busy(request.user, user_ids, start, end)
    except CalendarError as error:
        return JsonResponse({"error": error.code, "message": error.message}, status=400)
    return JsonResponse({"users": {
        str(pk): [[moment.isoformat(), finish.isoformat()] for moment, finish in pairs]
        for pk, pairs in intervals.items()}})
