"""Срез 045: регистрация приложения, статики, шаблонов, иконки и уведомлений (FR-1301, FR-1310)."""
from pathlib import Path

import pytest
from django.apps import apps
from django.conf import settings

from tests import support

pytestmark = pytest.mark.django_db
BACKEND = Path(__file__).resolve().parents[1]


def test_feedback_app_urls_static_templates_and_icon_are_wired():
    assert "apps.feedback" in settings.INSTALLED_APPS
    assert list(settings.INSTALLED_APPS)[-1] == "apps.feedback"
    assert apps.get_app_config("feedback").verbose_name == "Обратная связь"
    for rel in ("templates/feedback/list.html", "templates/feedback/item.html",
                "templates/feedback/form.html", "templates/feedback/backlog.html",
                "templates/feedback/poll_form.html", "static/feedback/feedback.css",
                "templates/icons/feedback.html"):
        assert (BACKEND / rel).is_file(), rel
    assets = (BACKEND / "templates" / "_assets.html").read_text(encoding="utf-8")
    assert 'ns == "feedback"' in assets and "feedback/feedback.css" in assets
    css = (BACKEND / "static" / "feedback" / "feedback.css").read_text(encoding="utf-8")
    assert ".feedback-grid" in css and "var(--" in css


def test_notification_kinds_and_audit_labels_are_registered():
    from apps.notify.services import kinds

    catalog = {kind.code: kind for kind in kinds.catalog()}
    status, new = catalog["feedback.status"], catalog["feedback.new"]
    assert (status.title, status.module, status.order, tuple(status.default_channels)) == (
        "Статус обращения изменён", "Обратная связь", 78, ("portal",))
    assert (new.title, new.module, new.order, tuple(new.default_channels)) == (
        "Новое обращение", "Обратная связь", 79, ("portal",))
    assert status.channels is None and new.channels is None


def test_file_purpose_and_audit_labels_are_registered():
    from apps.core import extensions
    from apps.core.services import audit_labels

    purposes = [purpose.purpose for func in extensions.registered("file_purposes") for purpose in func()]
    assert "feedback" in purposes
    labels = audit_labels.extra("actions")
    for action in ("feedback.item_status_changed", "feedback.item_moderated", "feedback.item_reordered"):
        assert action in labels
