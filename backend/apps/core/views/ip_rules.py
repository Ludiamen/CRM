"""Стоп-лист IP `/settings/security/ip/` (PLAN-027, FR-1087…FR-1089)."""
import datetime

from django.http import HttpResponseRedirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.core.models import IPRule
from apps.core.services import ip_rules
from apps.core.services.permissions import require_permission

from .common import flash, render_page

URL = "/settings/security/ip/"


def _expires(raw: str):
    """Дата «до» (ДД.ММ.ГГГГ или ГГГГ-ММ-ДД) → конец дня по Москве; пусто — бессрочно."""
    from apps.core.widgets import parse_date

    value = (raw or "").strip()
    if not value:
        return None
    day = parse_date(value)
    if day is None:
        raise ValueError("Срок: дата в виде ДД.ММ.ГГГГ или пусто.")
    end = datetime.datetime.combine(day, datetime.time.max, tzinfo=timezone.get_current_timezone())
    if end <= timezone.now():
        raise ValueError("Срок уже прошёл.")
    return end


@require_permission("settings.security")
@require_http_methods(["GET", "POST"])
def page(request):
    errors, values = [], {"address": "", "comment": "", "expires": ""}
    if request.method == "POST":
        action = request.POST.get("action", "add")
        if action == "remove":
            rule = IPRule.objects.filter(pk=request.POST.get("rule_id", "")).first()
            if rule is None:
                flash(request, "Такого правила нет.", error=True)
            else:
                ip_rules.remove(rule, actor=request.user, ip=request.client_ip)
                flash(request, f"Правило снято: {rule.address}.")
            return HttpResponseRedirect(URL)
        values = {"address": request.POST.get("address", "").strip(),
                  "comment": request.POST.get("comment", "").strip(),
                  "expires": request.POST.get("expires", "").strip()}
        try:
            expires_at = _expires(values["expires"])
            if ip_rules.self_matches(values["address"], request.client_ip) and request.POST.get("confirm") != "1":
                errors.append("Правило накрывает ваш текущий адрес: доступ к порталу закроется и для вас. "
                              "Поставьте подтверждение, если это осознанное решение.")
                raise ip_rules.IPRuleError("")
            rule = ip_rules.create(address=values["address"], comment=values["comment"], expires_at=expires_at,
                                   actor=request.user, ip=request.client_ip)
        except (ip_rules.IPRuleError, ValueError) as error:
            if str(error):
                errors.append(str(error))
        if not errors:
            flash(request, f"Адрес закрыт: {rule.address}.")
            return HttpResponseRedirect(URL)
    rules = [{"pk": rule.pk, "address": rule.address, "comment": rule.comment, "expires_at": rule.expires_at}
             for rule in IPRule.objects.order_by("address")]
    return render_page(request, "settings/ip_rules.html", {"rules": rules, "errors": errors, "values": values})
