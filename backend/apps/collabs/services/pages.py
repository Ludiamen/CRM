"""Данные страниц коллаб с ограниченным числом запросов (SPEC-033, NFR-860).

Список и страница отдают участников без запроса на каждого: не более десяти
запросов к базе независимо от числа участников. Чат читается последними 50
сообщениями, задачи — до 100, диск — корнем хранилища.
"""
from django.http import Http404

from apps.collabs.models import CollabInvite, CollabMember
from apps.collabs.services import access, collabs as collab_service
from apps.core.models import UserKind
from apps.disk.models import DiskFile, DiskFolder
from apps.tasks.models import Task

HISTORY_LIMIT = 50
TASKS_LIMIT = 100


def list_context(user) -> dict:
    """Список своих коллаб с владельцами, участниками и непрочитанным (3–4 запроса)."""
    rows = list(access.list_for(user).select_related("owner", "chat").prefetch_related("members__user"))
    counts = _counts(user, rows)
    for row in rows:
        row.unread = counts.get(row.chat_id, 0)
    return {"collabs": rows, "can_create": access.can_create(user)}


def _counts(user, rows) -> dict:
    if not rows:
        return {}
    from apps.messenger.services import unread

    return unread.counts(user)


def page_context(user, collab) -> dict:
    """Обзор коллабы: участники, чат, задачи, диск и приглашения (не более 10 запросов)."""
    role = access.role_of(user, collab)
    if role is None:
        raise Http404
    members = list(collab.members.select_related("user").order_by("created_at", "pk"))
    messages = _messages(collab)
    tasks = list(Task.objects.filter(collab=collab, deleted_at__isnull=True)
                 .select_related("assignee", "author").order_by("-updated_at", "-pk")[:TASKS_LIMIT])
    disk = collab_service.disk_for(collab)
    folders = list(DiskFolder.objects.filter(disk=disk, parent=None, deleted_at__isnull=True)
                   .order_by("name"))
    files = list(DiskFile.objects.filter(disk=disk, folder=None, deleted_at__isnull=True)
                 .select_related("created_by", "current_version").order_by("name"))
    invites = list(CollabInvite.objects.filter(collab=collab, used_at__isnull=True, revoked_at__isnull=True)
                   .select_related("user", "invited_by").order_by("-created_at"))
    employee = getattr(user, "kind", None) != UserKind.GUEST
    return {
        "collab": collab,
        "role": role,
        "members": members,
        "messages": messages,
        "tasks": tasks,
        "disk": disk,
        "folders": folders,
        "files": files,
        "invites": invites,
        "can_manage": employee and role in (CollabMember.Role.OWNER, CollabMember.Role.MODERATOR),
        "can_edit": employee and role == CollabMember.Role.OWNER,
        "can_leave": role != CollabMember.Role.OWNER,
    }


def chat_context(user, collab) -> dict:
    """История чата коллабы: последние 50 сообщений одним запросом."""
    role = access.role_of(user, collab)
    if role is None:
        raise Http404
    return {"collab": collab, "role": role,
            "messages": _messages(collab), "can_manage": access.can_manage_members(user, collab)}


def _messages(collab):
    from apps.messenger.services import page as messenger_page

    messages, _more = messenger_page.history(collab.chat, limit=HISTORY_LIMIT)
    return messages