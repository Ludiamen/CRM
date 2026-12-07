"""Страница мессенджера, список чатов, беседа и история порциями (срез 008, T-8207/T-8208; срез 032, T-32009).

PLAN-008 «Список чатов и порядок», «Беседа и история порциями», «360 px и две колонки»; CONTRACT-008 § 10.1–10.2,
12.1–12.4. Список — один запрос `chats.rows` с порядком `COALESCE(last_message_at, created_at) DESC, id DESC`.
Беседа — `members.get_chat` (чужой чат — 404 как несуществующий), история последних 50, поле ввода и узел
соединения `/ws/messenger/?chat=<id>`; старые — `GET …/messages/?before=<ISO>,<id>` по курсору
`(created_at, id) < (%s, %s)` без `OFFSET`. Неверный `before` читается как отсутствующий.

PLAN-032 (T-32009): сообщение бота показывает имя и пометку «бот» без ссылки на карточку; `own` у него всегда
ложен; состав группы и «Общего чата» показывает ботов отдельной строкой «<имя> (бот)»; личный диалог с выключенным
или удалённым ботом читается, но поле ввода скрыто (`send_blocked`).
"""
from datetime import datetime
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.models import User
from apps.core.services import permissions
from apps.core.views.common import render_page
from apps.messenger.models import Chat
from apps.messenger.services import chats, members, read, unread
from apps.messenger.services import page as page_service
from apps.messenger.services import pins as pin_service
from apps.messenger.services import reactions as reaction_service
from apps.messenger.services import reminders as reminder_service
from apps.messenger.services import text as text_service
from apps.messenger.views import chats as chat_views

# Ключи строки запроса страницы и списка — белый список (CONTRACT-008, 10.1).
PAGE_KEYS = ("q", "to", "bot")
LIST_KEYS = ("q",)


def _value(request, key: str) -> str:
    """Значение разрешённого ключа или пустая строка; прочие ключи в работу не идут."""
    return (request.GET.get(key) or "").strip()


@login_required
@require_GET
def page(request):
    """`GET /messenger/` — список чатов, вкладки и поле ввода; `?to=` — страница «Написать» (T-8203).

    На широком экране справа открыта первая беседа списка (CONTRACT-008 10.1, FR-673). Отметку прочтения
    показ списка не ставит: открытие беседы отмечается её собственной страницей и отметкой `read`.
    """
    if "to" in request.GET or "bot" in request.GET:
        return chat_views.write(request)
    query = _value(request, "q")
    rows = chats.rows(request.user, query)
    context = {"mode": "list", "rows": rows, "q": query, "errors": {}}
    if rows:
        try:
            first = members.get_chat(request.user, rows[0].id)
        except Http404:
            first = None
        if first is not None:
            messages, more = page_service.history(first)
            context.update(_chat_context(request, first, messages, more))
    return render_page(request, "messenger/page.html", context)


@login_required
@require_GET
def list_fragment(request):
    """`GET /messenger/list/` — фрагмент списка для HTMX и смены `q`."""
    query = _value(request, "q")
    return render_page(request, "messenger/_list.html",
                       {"rows": chats.rows(request.user, query), "q": query})


@login_required
@require_GET
def chat(request, chat_id: int):
    """`GET /messenger/chats/<id>/` — беседа: шапка, история 50, поле ввода и узел соединения (FR-658)."""
    found = members.get_chat(request.user, chat_id)
    read.mark(found, request.user)
    messages, more = page_service.history(found)
    return render_page(request, "messenger/chat.html", _chat_context(request, found, messages, more))


@login_required
@require_GET
def history(request, chat_id: int):
    """`GET /messenger/chats/<id>/messages/?before=<ISO>,<id>` — предыдущие 50 сообщений фрагментом (FR-658)."""
    found = members.get_chat(request.user, chat_id)
    before = _cursor(request.GET.get("before"))
    messages, more = page_service.history(found, before)
    context = _chat_context(request, found, messages, more)
    context["fragment"] = True
    return render_page(request, "messenger/_history.html", context)


def _chat_context(request, chat, messages, more) -> dict:
    """Контекст беседы и фрагмента истории: название, участники, сообщения, курсор и адрес соединения."""
    last_own = read.last_own(chat, request.user)
    readers, audience = read.line(chat, last_own)
    pinned = pin_service.pinned_for(chat, request.user)
    return {
        "chat": chat,
        "title": page_service.chat_title(chat, request.user),
        "member_names": _member_names(chat),
        "items": message_items(messages, request.user, chat),
        "pinned": pinned,
        "pinned_text": text_service.snippet(pinned.message.text, 120) if pinned else "",
        "more_url": _more_url(chat, messages) if more else "",
        "ws_url": f"/ws/messenger/?chat={chat.pk}",
        "read_message_id": last_own.pk if last_own is not None else None,
        "read_text": f"Прочитали {readers} из {audience}" if last_own is not None and audience else "",
        "can_leave": members.is_member(request.user, chat),
        "can_delete": _can_delete(chat, request.user),
        "send_blocked": _send_blocked(chat),
        "is_bot_chat": chat.bots.exists(),
        "can_manage_bots": chat.kind == Chat.Kind.GROUP and chats.is_creator_in_chat(chat, request.user),
        "chat_bots": members.bot_members(chat),
        "available_bots": _available_bots(chat),
    }


def _available_bots(chat) -> list:
    """Активные боты, которых ещё нет в групповом чате, — для формы создателя (SPEC-032, FR-1181)."""
    if chat.kind != Chat.Kind.GROUP:
        return []
    from apps.messenger.models import Bot, BotChat

    busy = BotChat.objects.filter(chat=chat).values_list("bot_id", flat=True)
    return list(Bot.objects.filter(deleted_at__isnull=True, state=Bot.State.ACTIVE)
                .exclude(pk__in=busy).order_by("name", "pk")[:50])


def _can_delete(chat, user) -> bool:
    """Кому видна форма удаления: создатель группового, администратор портала — у чата отдела (FR-648, 672)."""
    if chat.kind == Chat.Kind.GROUP:
        return chats.is_creator_in_chat(chat, user)
    if chat.kind == Chat.Kind.DEPARTMENT:
        return permissions.has_permission(user, "settings.portal")
    return False


def _send_blocked(chat) -> bool:
    """Личный диалог с выключенным или удалённым ботом: история читается, поле ввода скрыто (FR-1171, FR-1184)."""
    if chat.kind != Chat.Kind.PERSONAL:
        return False
    from apps.messenger.models import Bot

    return (Bot.objects.filter(chats__chat=chat)
            .exclude(state=Bot.State.ACTIVE, deleted_at__isnull=True)
            .exists())


def message_items(messages, user, chat=None) -> list[dict]:
    """Сообщения для шаблона: свой/чужой, готовый безопасный текст и цитата (5.2, 12.3; SPEC-032, T-32009).

    В беседе упоминание человека — всегда ссылка на карточку (`a[data-mention][href="/staff/<id>/"]`, 12.6);
    сообщение бота — чужое (`own` ложен), карточки сотрудника у его автора нет. Ожидающие напоминания
    сотрудника выбираются одним запросом на список (SPEC-030, NFR-831).
    """
    messages = list(messages)
    items = []
    counts = reaction_service.counts_for(messages, user)
    people = reaction_service.people_map(messages)
    choices = reaction_service.REACTIONS
    pending = reminder_service.pending_for(user, [message.pk for message in messages])
    presets = [(key, label) for key, (label, _minutes) in reminder_service.PRESETS.items()]
    for message in messages:
        granted = permissions.has_permission(user, "staff.view") or message.author_id == getattr(user, "pk", None)
        items.append({
            "message": message,
            "own": message.author_id is not None and message.author_id == getattr(user, "pk", None),
            "body_html": (text_service.render_plain(message.text, link_staff=granted,
                                                    chat=chat or message.chat, viewer=user)
                          if message.text else ""),
            "quote": message.quote,
            "quote_text": _quote_text(message.quote),
            "files": list(message.files.all()),
            "can_create_task": bool(not message.is_system
                                    and permissions.has_permission(user, "tasks.use")),
            "reactions": counts[message.pk],
            "reaction_people": people[message.pk],
            "reaction_choices": choices,
            "can_react": not message.is_system and message.deleted_at is None,
            "reminder": pending.get(message.pk),
            "reminder_presets": presets,
            "reminder_custom": "",
            "reminder_error": "",
        })
    return items


def _quote_text(quote) -> str:
    """Текст цитаты: у удалённого исходного — «Сообщение удалено» (FR-654, 657)."""
    if quote is None:
        return ""
    return "Сообщение удалено" if quote.deleted_at is not None else quote.text


def _more_url(chat, messages) -> str:
    """Адрес предыдущей порции: курсор самого старого показанного сообщения, `+` кодируется `%2B` (10.1)."""
    if not messages:
        return ""
    oldest = messages[0]
    return "/messenger/chats/{}/messages/?{}".format(
        chat.pk, urlencode({"before": f"{oldest.created_at.isoformat()},{oldest.pk}", "chat": chat.pk}))


def _member_names(chat) -> list[str]:
    """ФИО участников для шапки: групповой, отдел и «Общий чат» — состав на момент просмотра (у чата отдела он
    считается по поддереву, FR-650); у «Общего чата» — до 20 имён и многоточие. У личного диалога состав не
    повторяется: название беседы — это уже ФИО собеседника (проход T-8301: в шапке было два одинаковых ФИО).
    Боты — отдельной строкой «<имя> (бот)» после сотрудников (SPEC-032, FR-1181)."""
    if chat.kind == Chat.Kind.PERSONAL:
        return []
    ids = members.members(chat)
    names = list(User.objects.filter(pk__in=ids).order_by("full_name").values_list("full_name", flat=True))
    names.extend(f"{bot.name} (бот)" for bot in members.bot_members(chat))
    if chat.kind == Chat.Kind.GENERAL and len(names) > 20:
        return names[:20] + ["…"]
    return names


def _cursor(raw):
    """`before=<ISO>,<id>` → `(datetime, id)`; пустое, неверное и без запятой — `None` (как отсутствующее)."""
    if not raw or "," not in raw:
        return None
    at_part, _, id_part = raw.rpartition(",")
    try:
        at = datetime.fromisoformat(at_part.replace("Z", "+00:00"))
        number = int(id_part)
    except (ValueError, TypeError):
        return None
    if timezone.is_naive(at):
        at = timezone.make_aware(at)
    return at, number