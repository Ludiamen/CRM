"""Страницы приглашения и входа гостя (SPEC-033, T-33008, T-33009).

Код приглашения приходит только телом POST: `/collab/join/#<код>` читает
фрагмент скрипт `exchange.js`. После пароля гость активен, получает членство
коллабы и строку чата и сразу входит — без TOTP. Гостевой вход отдельный;
сотрудник на нём и гость на `/login/` получают один общий отказ.
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.collabs.models import Collab, CollabInvite
from apps.collabs.services import access, guest_auth, invites, members as member_service, pages
from apps.collabs.services import collabs as collab_service
from apps.core.models import User, UserKind
from apps.core.services import file_response, login, passwords, security_settings, sessions
from apps.core.views.common import flash, render_page, user_agent
from apps.disk.models import DiskFile, DiskFolder
from apps.disk.services import files as disk_files
from apps.disk.services import storages as disk_storages
from apps.disk.services.storages import DiskError
from apps.messenger.services import messages as message_service
from apps.messenger.services.errors import MessengerError
from apps.tasks.models import Task
from apps.tasks.services import access as task_access
from apps.tasks.services import tasks as task_service
from apps.tasks.services.errors import TasksError

INVITE_SESSION = "collab_invite_id"
JOIN_DEAD = ("Ссылка недействительна: срок её действия истёк, она уже использована или заменена новой. "
             "Попросите владельца коллабы отправить приглашение заново.")
GUEST_LOGIN_FAILED = "Не удалось войти: проверьте почту и пароль и попробуйте ещё раз."


def _redirect(url: str) -> HttpResponseRedirect:
    return HttpResponseRedirect(url)


@require_GET
def index(request):
    """Список своих коллаб: сотрудник с правом `collabs.use` или участник (в том числе гость)."""
    if not request.user.is_authenticated:
        return _redirect(f"/login/?next={request.path}")
    if not access.can_use_list(request.user):
        raise PermissionDenied
    return render_page(request, "collab/index.html", pages.list_context(request.user))


@require_GET
def join_start(request):
    """Страница ссылки: код лежит во фрагменте и приходит на обмен телом POST."""
    return render_page(request, "collab/join.html", {})


@require_POST
def join_exchange(request):
    invite = invites.exchange(request.POST.get("code", ""))
    if invite is None:
        return render_page(request, "collab/join.html", {"error": JOIN_DEAD})
    request.session[INVITE_SESSION] = invite.pk
    return _redirect("/collab/join/password/")


def _live_invite(request):
    return invites.get_live(request.session.get(INVITE_SESSION))


@require_http_methods(["GET", "POST"])
def join_password(request):
    invite = _live_invite(request)
    if invite is None:
        request.session.pop(INVITE_SESSION, None)
        error = JOIN_DEAD if request.method == "POST" else ""
        return render_page(request, "collab/join.html", {"error": error})
    context = {"min_length": security_settings.get().password_min_length,
               "email": invite.email, "collab": invite.collab}
    if request.method == "POST":
        first, second = request.POST.get("password1", ""), request.POST.get("password2", "")
        if first != second:
            context["errors"] = ["Пароли не совпадают."]
        else:
            try:
                user = invites.accept(invite, first, ip=request.client_ip)
            except passwords.PolicyError as error:
                context["errors"] = error.messages
            except invites.InviteError:
                request.session.pop(INVITE_SESSION, None)
                return render_page(request, "collab/join.html", {"error": JOIN_DEAD})
            else:
                request.session.pop(INVITE_SESSION, None)
                login.complete_guest(request, user, ip=request.client_ip, user_agent=user_agent(request))
                return _redirect("/collab/")
    return render_page(request, "collab/join_password.html", context)


@require_http_methods(["GET", "POST"])
def guest_login(request):
    """Вход гостя: почта и пароль, без TOTP; сотруднику и неактивному гостю — общий отказ."""
    if (request.user.is_authenticated and getattr(request.user, "kind", None) == UserKind.GUEST
            and not sessions.is_limited(request)):
        return _redirect("/collab/")
    context = {"action": "/collab/login/", "idle": request.GET.get("idle") == "1",
               "expired": request.GET.get("expired") == "1"}
    if request.method == "POST":
        user = guest_auth.authenticate(request.POST.get("email", ""), request.POST.get("password", ""),
                                       ip=request.client_ip, user_agent=user_agent(request))
        if user is None:
            context["error"] = GUEST_LOGIN_FAILED
            return render_page(request, "collab/login.html", context)
        login.complete_guest(request, user, ip=request.client_ip, user_agent=user_agent(request))
        return _redirect("/collab/")
    return render_page(request, "collab/login.html", context)


@require_POST
def guest_logout(request):
    if not request.user.is_authenticated or getattr(request.user, "kind", None) != UserKind.GUEST:
        raise Http404
    guest_auth.logout(request, ip=request.client_ip)
    return _redirect("/collab/login/")

# --- Жизненный цикл, участники, чат, задачи и диск (T-33012…T-33017) ---------------------------------------------

def _live_collab(request, collab_id) -> Collab:
    """Живая коллаба для участника; чужая, несуществующая и удалённая — один 404."""
    collab = (Collab.objects.select_related("owner", "chat")
              .filter(pk=collab_id).first())
    if collab is None:
        raise Http404
    access.require_member(request.user, collab)
    return collab


def _back(collab) -> str:
    return f"/collab/{collab.pk}/"


@require_http_methods(["GET", "POST"])
def new_collab(request):
    """Создать коллабу: сотрудник с правом `collabs.use` (FR-1187)."""
    if not request.user.is_authenticated:
        return _redirect(f"/login/?next={request.path}")
    if not access.can_create(request.user):
        raise PermissionDenied
    context = {"form": {"title": "", "description": ""}, "errors": []}
    if request.method == "POST":
        context["form"] = {"title": request.POST.get("title", ""),
                           "description": request.POST.get("description", "")}
        try:
            collab = collab_service.create(request.user, title=context["form"]["title"],
                                           description=context["form"]["description"])
        except collab_service.CollabError as error:
            context["errors"] = [str(error)]
        else:
            flash(request, "Коллаба создана.")
            return _redirect(_back(collab))
    return render_page(request, "collab/new.html", context)


@require_GET
def collab_page(request, collab_id):
    """Обзор коллабы: участники, чат, задачи, диск и приглашения (FR-1187, FR-1193…FR-1195)."""
    collab = _live_collab(request, collab_id)
    return render_page(request, "collab/page.html", pages.page_context(request.user, collab))


@require_POST
def rename_collab(request, collab_id):
    collab = _live_collab(request, collab_id)
    access.require_owner(request.user, collab)
    try:
        collab_service.rename(collab, title=request.POST.get("title", ""), actor=request.user)
    except collab_service.CollabError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Название коллабы изменено.")
    return _redirect(_back(collab))


@require_POST
def delete_collab(request, collab_id):
    collab = _live_collab(request, collab_id)
    access.require_owner(request.user, collab)
    collab_service.delete(collab, actor=request.user)
    flash(request, "Коллаба удалена.")
    return _redirect("/collab/")


@require_http_methods(["GET", "POST"])
def members_page(request, collab_id):
    collab = _live_collab(request, collab_id)
    if request.method == "GET":
        return render_page(request, "collab/members.html", _members_context(request.user, collab))
    access.require_manager(request.user, collab)
    user = User.objects.filter(pk=request.POST.get("user") or 0).first()
    if user is None:
        flash(request, "Выберите сотрудника из справочника.", error=True)
    else:
        try:
            member_service.add_employee(request.user, collab, user,
                                        role=request.POST.get("role") or "member")
        except member_service.MemberError as error:
            flash(request, str(error), error=True)
        else:
            flash(request, "Сотрудник добавлен в коллабу.")
    return _redirect(f"{_back(collab)}members/")


def _members_context(user, collab) -> dict:
    rows = list(collab.members.select_related("user").order_by("created_at", "pk"))
    people = (User.objects.filter(kind=UserKind.EMPLOYEE, state="active")
              .exclude(pk__in=[row.user_id for row in rows]).order_by("full_name")[:500])
    return {"collab": collab, "members": rows, "employees": people,
            "role": access.role_of(user, collab),
            "can_manage": access.can_manage_members(user, collab),
            "can_edit": access.can_edit(user, collab),
            "can_leave": access.role_of(user, collab) != "owner"}


@require_POST
def member_role(request, collab_id, user_id):
    collab = _live_collab(request, collab_id)
    access.require_owner(request.user, collab)
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise Http404
    try:
        member_service.change_role(request.user, collab, user, request.POST.get("role", ""))
    except member_service.MemberError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Роль изменена.")
    return _redirect(f"{_back(collab)}members/")


@require_POST
def member_remove(request, collab_id, user_id):
    collab = _live_collab(request, collab_id)
    access.require_manager(request.user, collab)
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise Http404
    try:
        member_service.remove_member(request.user, collab, user)
    except member_service.MemberError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Участник исключён.")
    return _redirect(f"{_back(collab)}members/")


@require_POST
def leave_collab(request, collab_id):
    collab = _live_collab(request, collab_id)
    try:
        member_service.leave(request.user, collab)
    except member_service.MemberError as error:
        flash(request, str(error), error=True)
        return _redirect(_back(collab))
    flash(request, "Вы вышли из коллабы.")
    return _redirect("/collab/")


@require_http_methods(["GET", "POST"])
def invites_page(request, collab_id):
    collab = _live_collab(request, collab_id)
    access.require_manager(request.user, collab)
    if request.method == "POST":
        try:
            invites.invite_guest(request.user, collab, email=request.POST.get("email", ""),
                                 full_name=request.POST.get("full_name", ""), ip=request.client_ip)
        except invites.InviteError as error:
            flash(request, str(error), error=True)
        else:
            flash(request, "Приглашение отправлено на почту гостя.")
        return _redirect(f"{_back(collab)}invites/")
    rows = list(CollabInvite.objects.filter(collab=collab, used_at__isnull=True, revoked_at__isnull=True)
                .select_related("user", "invited_by").order_by("-created_at"))
    return render_page(request, "collab/invites.html",
                       {"collab": collab, "invites": rows, "can_manage": True})


@require_POST
def invite_reissue(request, collab_id, invite_id):
    collab = _live_collab(request, collab_id)
    access.require_manager(request.user, collab)
    invite = CollabInvite.objects.select_related("collab", "user").filter(
        pk=invite_id, collab=collab).first()
    if invite is None:
        raise Http404
    try:
        invites.reissue(request.user, invite, ip=request.client_ip)
    except invites.InviteError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Приглашение отправлено заново.")
    return _redirect(f"{_back(collab)}invites/")


@require_POST
def invite_revoke(request, collab_id, invite_id):
    collab = _live_collab(request, collab_id)
    access.require_manager(request.user, collab)
    invite = CollabInvite.objects.select_related("collab", "user").filter(
        pk=invite_id, collab=collab).first()
    if invite is None:
        raise Http404
    try:
        invites.revoke(request.user, invite, ip=request.client_ip)
    except invites.InviteError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Приглашение отозвано.")
    return _redirect(f"{_back(collab)}invites/")


@require_GET
def chat_page(request, collab_id):
    collab = _live_collab(request, collab_id)
    return render_page(request, "collab/chat.html", pages.chat_context(request.user, collab))


@require_POST
def message_send(request, collab_id):
    collab = _live_collab(request, collab_id)
    try:
        message_service.send(collab.chat, request.user, request.POST.get("text", ""))
    except MessengerError as error:
        flash(request, error.message or "Сообщение не отправлено.", error=True)
    return _redirect(f"{_back(collab)}chat/")


@require_POST
def message_delete(request, collab_id, message_id):
    collab = _live_collab(request, collab_id)
    from apps.messenger.models import Message

    message = Message.objects.filter(pk=message_id, chat_id=collab.chat_id).first()
    if message is None:
        raise Http404
    try:
        message_service.delete(message, request.user)
    except PermissionDenied:
        raise
    return _redirect(f"{_back(collab)}chat/")


@require_GET
def task_page(request, collab_id, task_id):
    collab = _live_collab(request, collab_id)
    task = (Task.objects.select_related("author", "assignee", "collab")
            .filter(pk=task_id, collab=collab, deleted_at__isnull=True).first())
    if task is None or not task_access.visible(request.user, task):
        raise Http404
    return render_page(request, "collab/task.html", {
        "collab": collab, "task": task,
        "can_status": task_access.can_change_status(request.user, task),
        "can_edit": task_access.can_edit_fields(request.user, task),
    })


@require_POST
def task_create(request, collab_id):
    collab = _live_collab(request, collab_id)
    assignee = (collab.members.select_related("user")
                .filter(user_id=request.POST.get("assignee") or 0).first())
    if assignee is None:
        flash(request, "Исполнитель — участник коллабы.", error=True)
        return _redirect(_back(collab))
    try:
        task_service.create(request.user, title=request.POST.get("title", ""),
                            description=request.POST.get("description", ""),
                            deadline=request.POST.get("deadline") or None,
                            assignee=assignee.user, collab=collab)
    except TasksError as error:
        flash(request, error.message or "Задача не создана.", error=True)
    else:
        flash(request, "Задача создана.")
    return _redirect(_back(collab))


@require_POST
def task_status(request, collab_id, task_id):
    collab = _live_collab(request, collab_id)
    task = Task.objects.filter(pk=task_id, collab=collab, deleted_at__isnull=True).first()
    if task is None:
        raise Http404
    try:
        task_service.change_status(request.user, task, request.POST.get("status", ""))
    except TasksError as error:
        flash(request, error.message or "Статус не изменён.", error=True)
    else:
        flash(request, "Статус задачи изменён.")
    return _redirect(f"{_back(collab)}tasks/{task.pk}/")


def _disk_context(collab, user) -> dict:
    disk = collab_service.disk_for(collab)
    return {
        "collab": collab, "disk": disk,
        "folders": list(DiskFolder.objects.filter(disk=disk, parent=None, deleted_at__isnull=True)
                        .order_by("name")),
        "files": list(DiskFile.objects.filter(disk=disk, folder=None, deleted_at__isnull=True)
                      .select_related("created_by", "current_version").order_by("name")),
        "can_write": disk_storages.can_write(user, disk),
        "can_manage": disk_storages.can_manage(user, disk),
    }


@require_GET
def disk_page(request, collab_id):
    collab = _live_collab(request, collab_id)
    return render_page(request, "collab/disk.html", _disk_context(collab, request.user))


@require_POST
def disk_upload(request, collab_id):
    collab = _live_collab(request, collab_id)
    disk = collab_service.disk_for(collab)
    try:
        disk_files.upload(request.user, disk, None, request.FILES.get("file"),
                          description=request.POST.get("description", ""), ip=request.client_ip)
    except DiskError as error:
        flash(request, error.message, error=True)
    else:
        flash(request, "Файл загружен и отправлен на проверку.")
    return _redirect(f"{_back(collab)}disk/")


@require_GET
def disk_download(request, collab_id, file_id):
    collab = _live_collab(request, collab_id)
    row = disk_files.file_or_none(request.user, file_id)
    if row is None or row.disk.collab_id != collab.pk:
        raise Http404
    path = disk_files.download_path(request.user, row)
    if path is None:
        raise Http404
    return file_response.download(row.current_version.stored_file, row.name)
