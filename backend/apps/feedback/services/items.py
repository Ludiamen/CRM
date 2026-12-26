"""Создание, правка, модерация и очередь обращений (SPEC-045 FR-1302…1307, FR-1310)."""
import datetime

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.services import audit
from apps.feedback.models import FeedbackItem, FeedbackLink
from apps.feedback.services import files, links
from apps.feedback.services.errors import FeedbackError

KINDS = {"remark", "idea"}
STATUSES = [choice.value for choice in FeedbackItem.Status]
STATUS_LABELS = dict(FeedbackItem.Status.choices)


def _clean_text(value, limit: int, field: str, message: str, *, minimum: int = 1) -> str:
    text = str(value or "").strip()
    if len(text) < minimum:
        raise FeedbackError(f"{field}_required", field, message)
    if len(text) > limit:
        raise FeedbackError("too_long", field, f"Предел: {limit} знаков.")
    return text


def validate_fields(data) -> tuple[str, str, str]:
    kind = (data.get("kind") or "remark").strip()
    if kind not in KINDS:
        raise FeedbackError("invalid_kind", "kind", "Выберите вид обращения.")
    title = _clean_text(data.get("title"), 200, "title", "Напишите заголовок (от 3 знаков).", minimum=3)
    text = _clean_text(data.get("text"), 5000, "text", "Напишите текст обращения.")
    return kind, title, text


def _link_values(data) -> list[str]:
    raw = data.getlist("links") if hasattr(data, "getlist") else ([data.get("links")] if data.get("links") else [])
    if len(raw) == 1 and "\n" in raw[0]:
        raw = raw[0].splitlines()
    return raw


def create_item(user, data, uploaded_files, *, host: str = "") -> FeedbackItem:
    kind, title, text = validate_fields(data)
    urls = links.normalize_links(_link_values(data), host=host)
    now = timezone.now()
    with transaction.atomic():
        next_rank = (FeedbackItem.objects.aggregate(value=Max("rank"))["value"] or 0) + 1
        item = FeedbackItem.objects.create(author=user, kind=kind, title=title, text=text,
                                           status=FeedbackItem.Status.NEW, rank=next_rank,
                                           created_at=now, updated_at=now)
        for order, url in enumerate(urls, 1):
            FeedbackLink.objects.create(item=item, url=url, order=order)
        files.add_uploads(user, item, uploaded_files)
        audit.record("feedback.item_created", actor=user, object_type="feedback.item", object_id=item.pk,
                     after={"kind": kind, "status": item.status})
    _notify_new(item, user)
    return item


def update_item(user, item, data, uploaded_files, *, host: str = "") -> FeedbackItem:
    if user.pk != item.author_id or item.status != FeedbackItem.Status.NEW:
        raise PermissionDenied
    kind, title, text = validate_fields(data)
    urls = links.normalize_links(_link_values(data), host=host)
    with transaction.atomic():
        item.kind, item.title, item.text = kind, title, text
        item.updated_at = timezone.now()
        item.save(update_fields=["kind", "title", "text", "updated_at"])
        item.links.all().delete()
        for order, url in enumerate(urls, 1):
            FeedbackLink.objects.create(item=item, url=url, order=order)
        files.add_uploads(user, item, uploaded_files)
        audit.record("feedback.item_updated", actor=user, object_type="feedback.item", object_id=item.pk,
                     after={"kind": kind, "status": item.status})
    return item


def _notify_new(item, actor) -> None:
    from django.apps import apps
    if not apps.is_installed("apps.notify"):
        return
    from apps.core.extensions import Draft
    from apps.core.services import permissions
    from apps.notify.services import dispatch

    drafts = [Draft(user_id=user.pk, text="Новое обращение в разделе «Обратная связь»",
                    url=f"/feedback/{item.pk}/", object_ref=f"feedback.item:{item.pk}")
              for user in permissions.users_with("feedback.manage") if user.pk != actor.pk]
    if drafts:
        dispatch.create("feedback.new", drafts)


def moderate_item(actor, item, status: str, release_label: str = "") -> FeedbackItem:
    if status not in STATUSES:
        raise FeedbackError("invalid_status", "status", "Неизвестный статус.")
    release_label = (release_label or "").strip()
    if len(release_label) > 100:
        raise FeedbackError("too_long", "release_label", "Предел: 100 знаков.")
    before = {"status": item.status, "release_label": item.release_label}
    changed_status = status != item.status
    with transaction.atomic():
        item.status = status
        item.release_label = release_label
        item.updated_at = timezone.now()
        item.save(update_fields=["status", "release_label", "updated_at"])
        audit.record("feedback.item_status_changed" if changed_status else "feedback.item_moderated",
                     actor=actor, object_type="feedback.item", object_id=item.pk,
                     before=before, after={"status": status, "release_label": release_label})
    if changed_status and item.author_id != actor.pk:
        from django.apps import apps
        if apps.is_installed("apps.notify"):
            from apps.core.extensions import Draft
            from apps.notify.services import dispatch
            dispatch.create("feedback.status", [Draft(
                user_id=item.author_id, text=f"Статус обращения изменён: {STATUS_LABELS[status]}",
                url=f"/feedback/{item.pk}/", object_ref=f"feedback.item:{item.pk}")])
    return item


def move_item(actor, item, direction: str) -> FeedbackItem:
    if direction not in ("up", "down"):
        raise FeedbackError("invalid_direction", "", "Неверное направление.")
    with transaction.atomic():
        rows = list(FeedbackItem.objects.filter(status=item.status)
                    .order_by("rank", "pk").select_for_update())
        index = next((i for i, row in enumerate(rows) if row.pk == item.pk), None)
        if index is None:
            return item
        target = index - 1 if direction == "up" else index + 1
        if target < 0 or target >= len(rows):
            return item
        rows[index], rows[target] = rows[target], rows[index]
        for position, row in enumerate(rows, 1):
            if row.rank != position:
                row.rank = position
                row.save(update_fields=["rank"])
        audit.record("feedback.item_reordered", actor=actor, object_type="feedback.item", object_id=item.pk,
                     after={"direction": direction})
    return rows[target] if False else item
