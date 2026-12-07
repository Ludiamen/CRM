"""Страницы групп (срез 021; SPEC-021, FR-979…997)."""
from django.http import Http404
from django.db.models import Q
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.services import permissions
from apps.core.views.common import render_page
from apps.core.widgets import parse_date
from apps.groups.models import Group, GroupInvite, GroupRequest
from apps.groups.services import access, flow, groups as group_service, members
from apps.groups.services.groups import GroupError
from apps.groups.services import tasks as group_tasks


def _error(exc: GroupError) -> dict:
    return {"field": exc.field, "code": exc.code, "message": exc.message}


def _group_or_404(group_id):
    group = Group.objects.filter(pk=group_id).first()
    if group is None or group.deleted_at is not None:
        raise Http404
    return group


def _date(value):
    if not value:
        return None
    parsed = parse_date(value)
    if parsed is None:
        raise GroupError("group_deadline_invalid", "deadline", "Укажите корректный срок проекта")
    return parsed


def _groups_for_form(user):
    return (access.visible_groups(user).filter(members__user=user, archived_at__isnull=True)
            .distinct().order_by("title", "pk"))


def _task_groups(user):
    if not permissions.has_permission(user, "tasks.use"):
        return []
    return list(_groups_for_form(user))


def _page(queryset, page):
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1
    offset = (page - 1) * 50
    rows = list(queryset[offset:offset + 51])
    return rows[:50], len(rows) > 50, page


def _context(request):
    user = request.user
    visible = access.visible_groups(user)
    query = (request.GET.get("q") or "").strip()
    if query:
        visible = visible.filter(Q(title__icontains=query) | Q(description__icontains=query))
    page = request.GET.get("page", 1)
    mine, mine_more, page = _page(visible.filter(members__user=user, archived_at__isnull=True).distinct().order_by("title", "pk"), page)
    open_groups, open_more, _ = _page(visible.filter(
        privacy=Group.Privacy.OPEN, archived_at__isnull=True).exclude(members__user=user).distinct().order_by("title", "pk"), page)
    archive_qs = access.archived_groups(user)
    if query:
        archive_qs = archive_qs.filter(Q(title__icontains=query) | Q(description__icontains=query))
    archive, archive_more, _ = _page(archive_qs.order_by("title", "pk"), page)
    invites, invites_more, _ = _page(GroupInvite.objects.filter(
        user=user, group__deleted_at__isnull=True, group__archived_at__isnull=True
    ).filter((Q(group__title__icontains=query) | Q(group__description__icontains=query)) if query else Q()).order_by("group__title", "group_id").select_related("group", "invited_by"), page)
    requests, requests_more, _ = _page(GroupRequest.objects.filter(
        user=user, group__deleted_at__isnull=True, group__archived_at__isnull=True
    ).filter((Q(group__title__icontains=query) | Q(group__description__icontains=query)) if query else Q()).order_by("group__title", "group_id").select_related("group"), page)
    return {
        "mine": mine, "open_groups": open_groups, "archive": archive, "search": query,
        "page": page, "has_next": mine_more or open_more or archive_more or invites_more or requests_more,
        "invites": invites, "requests": requests,
        "groups": _groups_for_form(user),
        "can_create": permissions.has_permission(user, "groups.create"),
    }


@require_GET
@permissions.require_permission("groups.use")
def group_list(request):
    return render_page(request, "groups/list.html", _context(request))


def _card_context(request, group):
    user = request.user
    full = access.can_view(user, group)
    role = access.member_role(user, group)
    invite = GroupInvite.objects.filter(
        group=group, user=user, group__deleted_at__isnull=True, group__archived_at__isnull=True).first()
    request_row = GroupRequest.objects.filter(
        group=group, user=user, group__deleted_at__isnull=True, group__archived_at__isnull=True).first()
    tasks = []
    if full and permissions.has_permission(user, "tasks.use"):
        tasks = list(group_tasks.visible_tasks(user, group))
    return {
        "group": group, "full": full, "role": role, "invite": invite, "request_row": request_row,
        "flow_settings": flow.settings_for(group) if full else None,
        "flow_distributors": group.members.filter(user__state="active").select_related("user").order_by("user__full_name", "user_id") if full else [],
        "can_request": access.can_request(user, group),
        "members": group.members.select_related("user").order_by("role", "user__full_name", "pk") if full else [],
        "tasks": tasks,
        "can_edit": access.can_edit(user, group), "can_manage": access.can_manage_members(user, group),
        "can_delete": access.can_delete(user, group),
        "is_member": access.is_member(user, group),
        "groups": _groups_for_form(user),
        "people": request.user.__class__.objects.exclude(state="dismissed").order_by("full_name", "pk"),
        "pending_requests": group.requests.select_related("user").order_by("created_at", "pk") if access.can_manage_members(user, group) else [],
        "pending_invites": group.invites.select_related("user").order_by("created_at", "pk") if access.can_manage_members(user, group) else [],

    }


@require_GET
@permissions.require_permission("groups.use")
def group_card(request, group_id):
    group = _group_or_404(group_id)
    if not access.can_view_card(request.user, group):
        raise Http404
    return render_page(request, "groups/card.html", _card_context(request, group))


@require_POST
@permissions.require_permission("groups.use")
def group_flow(request, group_id):
    group = _group_or_404(group_id)
    if not access.can_view(request.user, group):
        raise Http404
    try:
        expected = request.POST.get("updated_at", "")
        if request.POST.get("action") == "save":
            flow.save(request.user, group, mode=request.POST.get("mode"),
                      workdays=request.POST.get("workdays"),
                      distributor=request.POST.get("distributor") or None,
                      expected_updated_at=expected)
        elif request.POST.get("action") == "disable":
            flow.disable(request.user, group, expected_updated_at=expected)
        else:
            raise GroupError("flow_action_invalid", "action", "Неизвестное действие")
    except GroupError as exc:
        return render_page(request, "groups/card.html", {
            **_card_context(request, group), "flow_error": _error(exc), "flow_posted": request.POST})
    return redirect(f"/groups/{group.pk}/")


@require_http_methods(["GET", "POST"])
@permissions.require_permission("groups.use")
def group_new(request):
    if request.method == "GET":
        return render_page(request, "groups/form.html", {"group": None, "groups": _groups_for_form(request.user)})
    try:
        group = group_service.create(
            request.user, title=request.POST.get("title", ""), kind=request.POST.get("kind", "group"),
            privacy=request.POST.get("privacy", "open"), description=request.POST.get("description", ""),
            deadline=_date(request.POST.get("deadline", "")))
    except GroupError as exc:
        return render_page(request, "groups/form.html", {"group": None, "posted": request.POST, "error": _error(exc),
                                                         "groups": _groups_for_form(request.user)}, status=200)
    return redirect(f"/groups/{group.pk}/")


@require_http_methods(["GET", "POST"])
@permissions.require_permission("groups.use")
def group_edit(request, group_id):
    group = _group_or_404(group_id)
    if group.archived_at is not None or not access.can_edit(request.user, group):
        raise Http404
    if request.method == "GET":
        return render_page(request, "groups/form.html", {"group": group, "groups": _groups_for_form(request.user)})
    try:
        group_service.update(
            request.user, group, title=request.POST.get("title", ""),
            privacy=request.POST.get("privacy", group.privacy), description=request.POST.get("description", ""),
            deadline=_date(request.POST.get("deadline", "")))
    except GroupError as exc:
        return render_page(request, "groups/form.html", {"group": group, "posted": request.POST,
                                                         "error": _error(exc),
                                                         "groups": _groups_for_form(request.user)}, status=200)
    return redirect(f"/groups/{group.pk}/")


def _target(request):
    from apps.core.models import User, UserKind

    try:
        return User.objects.filter(pk=int(request.POST.get("user", "")), kind=UserKind.EMPLOYEE).first()
    except (TypeError, ValueError):
        return None


@require_POST
@permissions.require_permission("groups.use")
def group_action(request, group_id):
    group = _group_or_404(group_id)
    if not access.can_view_card(request.user, group):
        raise Http404
    action = request.POST.get("action", "")
    target = _target(request)
    try:
        if action == "join":
            members.join(request.user, group)
        elif action == "leave":
            members.leave(request.user, group)
        elif action == "accept":
            members.accept_invite(request.user, group)
        elif action == "decline":
            members.decline_invite(request.user, group)
        elif action == "request":
            members.request_join(request.user, group, message=request.POST.get("message", ""))
        elif action == "cancel_request":
            members.cancel_request(request.user, group)
        elif action == "invite" and target is not None:
            members.invite(request.user, group, target)
        elif action == "cancel_invite" and target is not None:
            members.cancel_invite(request.user, group, target)
        elif action == "approve" and target is not None:
            members.approve_request(request.user, group, target)
        elif action == "reject" and target is not None:
            members.reject_request(request.user, group, target)
        elif action == "remove" and target is not None:
            members.remove_member(request.user, group, target)
        elif action == "moderator" and target is not None:
            members.set_moderator(request.user, group, target)
        elif action == "unmoderate" and target is not None:
            members.unset_moderator(request.user, group, target)
        elif action == "transfer" and target is not None:
            group_service.transfer_owner(request.user, group, target)
        elif action == "archive":
            group_service.archive(request.user, group)
        elif action == "restore":
            group_service.restore(request.user, group)
        elif action == "delete":
            group_service.delete(request.user, group)
            return redirect("/groups/")
        else:
            raise GroupError("group_action_invalid", "action", "Неизвестное действие")
    except GroupError as exc:
        return render_page(request, "groups/card.html", {**_card_context(request, group), "error": _error(exc)},
                           status=200)
    return redirect(f"/groups/{group.pk}/")
