"""Страницы «Настройки портала → Чат-боты» (срез 032, T-32004; SPEC-032, FR-1180, FR-1181, FR-1184).

PLAN-032 «Страницы и меню»: список `/settings/bots/`, создание `/new/`, страница бота `/<id>/`
(имя, адрес, состояние), смена токена `token/`, мягкое удаление `delete/`, общий чат `general/`.
Право `bots.manage` проверяет декоратор раньше службы (NFR-854): без него 403, несуществующий и
удалённый бот — 404. Форма создания несёт предупреждение о передаче текста адресованных
сообщений и имени автора во внешний сервис и обязательную отметку (SPEC-032, сценарий 1.4);
токен показывается один раз — в ответе создания и смены, страницы GET его не содержат. Тексты
отказов бота — здесь: словарь среза не расширяется (этап 1 не меняет texts.py).
"""
from django.db.models import Count
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_http_methods

from apps.core.services.permissions import require_permission
from apps.core.views.common import render_page
from apps.messenger.models import Bot, BotChat, BotCommand, BotDelivery, Chat
from apps.messenger.services import bots as bot_service
from apps.messenger.services.errors import MessengerError

LIST_URL = "/settings/bots/"
PERMISSION = "bots.manage"
DELIVERIES_SHOWN = 5

ERROR_TEXTS = {
    "bot_name_range": "Имя бота — от 1 до 100 знаков",
    "bot_name_taken": "Бот с таким именем уже есть",
    "bot_webhook": "Адрес вебхука — только https, порт 443, без учётных данных",
    "bot_webhook_host": "Хост вебхука не разрешается или не публичен",
    "bot_confirm": "Отметьте предупреждение: без него бот не создаётся",
    "bot_deleted": "Бот удалён",
}
STATE_WORDS = {Bot.State.ACTIVE: "активен", Bot.State.DISABLED: "выключен"}


def _bot(bot_id: int) -> Bot:
    """Живой бот по номеру: несуществующий и удалённый — 404 (NFR-854)."""
    bot = Bot.objects.filter(pk=bot_id, deleted_at__isnull=True).first()
    if bot is None:
        raise Http404
    return bot


def _error(exc: MessengerError) -> dict:
    return {"field": exc.field, "code": exc.code, "message": ERROR_TEXTS.get(exc.code, exc.code)}


def _detail(request, bot, *, token: str = "", error: dict | None = None):
    """Страница бота: форма имени и адреса, состояние, команды и последние доставки без текста."""
    in_general = BotChat.objects.filter(bot=bot, chat__kind=Chat.Kind.GENERAL).exists()
    context = {
        "bot": bot,
        "state_word": STATE_WORDS.get(bot.state, bot.state),
        "token": token,
        "error": error,
        "in_general": in_general,
        "commands": list(BotCommand.objects.filter(bot=bot).order_by("name")),
        "deliveries": list(BotDelivery.objects.filter(bot=bot).order_by("-created_at")[:DELIVERIES_SHOWN]),
    }
    return render_page(request, "messenger/bot.html", context)


@require_permission(PERMISSION)
@require_http_methods(["GET"])
def list_page(request):
    """`GET /settings/bots/` — список ботов: имя, состояние, адрес, команды, доставки (FR-1180)."""
    bots = list(Bot.objects.filter(deleted_at__isnull=True).order_by("name"))
    command_counts = dict(BotCommand.objects.filter(bot__in=bots).values_list("bot")
                          .annotate(total=Count("id")))
    latest = {}
    for delivery in BotDelivery.objects.filter(bot__in=bots).order_by("-created_at")[:100]:
        latest.setdefault(delivery.bot_id, []).append(delivery)
    rows = [{
        "bot": bot,
        "state_word": STATE_WORDS.get(bot.state, bot.state),
        "commands_count": command_counts.get(bot.pk, 0),
        "deliveries": latest.get(bot.pk, [])[:DELIVERIES_SHOWN],
    } for bot in bots]
    return render_page(request, "messenger/bots.html", {"rows": rows})


@require_permission(PERMISSION)
@require_http_methods(["GET", "POST"])
def new_page(request):
    """`GET/POST /settings/bots/new/` — создание бота с предупреждением и отметкой (FR-1168, FR-1180).

    POST с отметкой создаёт бота и отвечает страницей бота с токеном — единственным показом.
    """
    if request.method == "GET":
        return render_page(request, "messenger/bot_new.html", {"error": None, "values": {}})
    try:
        bot, token = bot_service.create(request.POST.get("name"), request.POST.get("webhook_url"),
                                        request.user, confirmed=request.POST.get("confirm") == "1")
    except MessengerError as exc:
        values = {"name": request.POST.get("name") or "", "webhook_url": request.POST.get("webhook_url") or ""}
        return render_page(request, "messenger/bot_new.html", {"error": _error(exc), "values": values})
    return _detail(request, bot, token=token)


@require_permission(PERMISSION)
@require_http_methods(["GET", "POST"])
def detail(request, bot_id: int):
    """`GET/POST /settings/bots/<id>/` — имя, адрес и состояние бота (FR-1180, FR-1184)."""
    bot = _bot(bot_id)
    if request.method == "GET":
        return _detail(request, bot)
    action = (request.POST.get("action") or "save").strip()
    if action in ("enable", "disable"):
        bot_service.set_state(bot, request.user, action == "enable")
        return HttpResponseRedirect(f"{LIST_URL}{bot.pk}/")
    try:
        bot_service.update(bot, request.user, name=request.POST.get("name"),
                           webhook_url=request.POST.get("webhook_url"))
    except MessengerError as exc:
        return _detail(request, bot, error=_error(exc))
    return HttpResponseRedirect(f"{LIST_URL}{bot.pk}/")


@require_permission(PERMISSION)
@require_http_methods(["POST"])
def rotate(request, bot_id: int):
    """`POST /settings/bots/<id>/token/` — новый токен, показ один раз (FR-1179)."""
    bot = _bot(bot_id)
    token = bot_service.rotate_token(bot, request.user)
    return _detail(request, bot, token=token)


@require_permission(PERMISSION)
@require_http_methods(["POST"])
def delete(request, bot_id: int):
    """`POST /settings/bots/<id>/delete/` — мягкое удаление с подтверждением (FR-1184)."""
    bot = _bot(bot_id)
    if request.POST.get("confirm") != "1":
        return render_page(request, "messenger/bot_delete.html", {"bot": bot})
    bot_service.delete(bot, request.user)
    return HttpResponseRedirect(LIST_URL)


@require_permission(PERMISSION)
@require_http_methods(["POST"])
def general(request, bot_id: int):
    """`POST /settings/bots/<id>/general/` — добавить или убрать бота из «Общего чата» (FR-1181)."""
    bot = _bot(bot_id)
    action = (request.POST.get("action") or "").strip()
    if action == "add":
        bot_service.add_to_general(bot, request.user)
    elif action == "remove":
        bot_service.remove_from_general(bot, request.user)
    return HttpResponseRedirect(f"{LIST_URL}{bot.pk}/")
