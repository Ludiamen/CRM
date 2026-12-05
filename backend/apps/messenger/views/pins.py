"""Закрепление диалога и сообщения (SPEC-028, FR-1110…FR-1112)."""
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_POST

from apps.core.views.common import flash
from apps.messenger.models import Message
from apps.messenger.services import members, pins
from apps.messenger.services.errors import MessengerError


@login_required
@require_POST
def toggle_chat(request, chat_id: int):
    chat = members.get_chat(request.user, chat_id)
    pinned = pins.toggle_chat(chat, request.user)
    flash(request, "Чат закреплён в списке." if pinned else "Чат откреплён.")
    return HttpResponseRedirect("/messenger/")


@login_required
@require_POST
def pin_message(request, chat_id: int):
    chat = members.get_chat(request.user, chat_id)
    message = Message.objects.filter(pk=request.POST.get("message_id", ""), chat=chat).first()
    if message is None:
        raise Http404
    try:
        pins.pin_message(chat, message, request.user)
    except MessengerError:
        flash(request, "Это сообщение закрепить нельзя.", error=True)
    else:
        flash(request, "Сообщение закреплено.")
    return HttpResponseRedirect(f"/messenger/chats/{chat.pk}/")


@login_required
@require_POST
def unpin_message(request, chat_id: int):
    chat = members.get_chat(request.user, chat_id)
    if pins.unpin_message(chat, request.user):
        flash(request, "Закрепление снято.")
    else:
        flash(request, "Закреплённого сообщения нет.", error=True)
    return HttpResponseRedirect(f"/messenger/chats/{chat.pk}/")
