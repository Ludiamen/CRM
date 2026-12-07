"""Страницы приглашения и входа гостя (SPEC-033, T-33008, T-33009).

Код приглашения приходит только телом POST: `/collab/join/#<код>` читает
фрагмент скрипт `exchange.js`. После пароля гость активен, получает членство
коллабы и строку чата и сразу входит — без TOTP. Гостевой вход отдельный;
сотрудник на нём и гость на `/login/` получают один общий отказ.
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.collabs.services import access, guest_auth, invites, pages
from apps.core.models import UserKind
from apps.core.services import login, passwords, security_settings, sessions
from apps.core.views.common import render_page, user_agent

INVITE_SESSION = "collab_invite_id"
JOIN_DEAD = ("Ссылка недействительна: срок её действия истёк, она уже использована или заменена новой. "
             "Попросите владельца коллабы отправить приглашение заново.")
GUEST_LOGIN_FAILED = "Не удалось войти: проверьте почту и пароль и попробуйте ещё раз."


def _redirect(url: str) -> HttpResponseRedirect:
    return HttpResponseRedirect(url)


@require_GET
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