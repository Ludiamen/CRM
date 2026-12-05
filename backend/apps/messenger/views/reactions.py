"""Реакция на сообщение: действие и ответ фрагментом (SPEC-028, FR-1107…FR-1109)."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.messenger.models import Message
from apps.messenger.services import members, reactions
from apps.messenger.services.errors import MessengerError
from apps.messenger.views.pages import message_items


@login_required
@require_POST
def set_reaction(request, message_id: int):
    message = (Message.objects.filter(pk=message_id).select_related("chat", "author").first())
    if message is None:
        raise Http404
    if not members.is_member(request.user, message.chat):
        raise PermissionDenied
    try:
        reactions.set_reaction(message, request.user, request.POST.get("kind", ""))
    except MessengerError:
        return HttpResponseBadRequest("", content_type="text/plain; charset=utf-8")
    if request.headers.get("HX-Request") == "true":
        item = message_items([message], request.user, message.chat)[0]
        return render(request, "messenger/_message.html", {"item": item})
    return HttpResponseRedirect(f"/messenger/chats/{message.chat_id}/")