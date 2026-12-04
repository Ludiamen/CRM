"""Настройки автосообщений о приёме и увольнении (SPEC-026, FR-1073)."""
from django.views.decorators.http import require_http_methods

from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page
from apps.org.services import announcements


@require_permission("org.manage")
@require_http_methods(["GET", "POST"])
def settings(request):
    if request.method == "POST":
        announcements.save_settings(
            request.user,
            chat_on_hire=request.POST.get("chat_on_hire") == "on",
            feed_on_hire=request.POST.get("feed_on_hire") == "on",
            chat_on_dismiss=request.POST.get("chat_on_dismiss") == "on",
        )
        flash(request, "Настройки сохранены.")
    return render_page(request, "org/announcements/settings.html", {"settings": announcements.settings_row()})