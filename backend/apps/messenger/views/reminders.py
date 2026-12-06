"""Напоминание о сообщении: постановка и отмена (SPEC-030, FR-1138…FR-1140)."""
from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.messenger.models import Message
from apps.messenger.services import members, reminders
from apps.messenger.services.errors import MessengerError
from apps.messenger.views.pages import message_items


def _message(message_id: int) -> Message:
    message = (Message.objects.filter(pk=message_id)
               .select_related("chat", "author").first())
    if message is None:
        raise Http404
    return message


def _moment(request):
    """Момент из формы: выбран «Своё время» — поле даты, иначе пресет; пустое и неверное — отказ."""
    preset = request.POST.get("preset") or "20m"
    if preset == "custom":
        custom = (request.POST.get("remind_custom") or "").strip()
        if not custom:
            raise MessengerError("reminder_time", "remind_at")
        try:
            return datetime.fromisoformat(custom)
        except ValueError as error:
            raise MessengerError("reminder_time", "remind_at") from error
    return reminders.preset_moment(preset, timezone.now())


def _fragment(request, message, *, error="", custom=""):
    item = message_items([message], request.user, message.chat)[0]
    item["reminder_error"] = error
    item["reminder_custom"] = custom
    return render(request, "messenger/_message.html", {"item": item})


def _done(request, message):
    if request.headers.get("HX-Request") == "true":
        return _fragment(request, message)
    return HttpResponseRedirect(f"/messenger/chats/{message.chat_id}/")


@login_required
@require_POST
def set_reminder(request, message_id: int):
    """Поставить или заменить напоминание; не-участник получает 404, как при чтении чата."""
    message = _message(message_id)
    members.get_chat(request.user, message.chat_id)
    try:
        reminders.set_reminder(message, request.user, _moment(request))
    except MessengerError as error:
        if error.code == "message_missing":
            return HttpResponseBadRequest(error.message, content_type="text/plain; charset=utf-8")
        return _fragment(request, message, error=error.message,
                         custom=(request.POST.get("remind_custom") or "").strip())
    return _done(request, message)


@login_required
@require_POST
def cancel_reminder(request, message_id: int):
    """Отменить своё ожидающее напоминание."""
    message = _message(message_id)
    members.get_chat(request.user, message.chat_id)
    reminders.cancel_reminder(message, request.user)
    return _done(request, message)