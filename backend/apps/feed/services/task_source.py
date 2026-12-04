"""Провайдер источника «лента» для точек задач (SPEC-024, FR-1028…FR-1035).

Модуль не импортирует `apps.tasks`: предзаполнение и справка отдаются через точки расширения ядра,
отметка о задаче ставится подписчиком шины. Служебный комментарий создаётся `comments.add_service`.
"""
import logging

from django.conf import settings

from apps.core.models import Comment, User
from apps.feed.models import FeedComment, Post
from apps.feed.services import comments, visibility

logger = logging.getLogger(__name__)

POST_LABEL = "Запись ленты"
COMMENT_LABEL = "Комментарий"


def _first_line(text: str) -> str:
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            return line
    return ""


def _post_path(post_id: int) -> str:
    return f"/feed/{post_id}/"


def _comment_path(post_id: int, comment_id: int) -> str:
    return f"/feed/{post_id}/#c{comment_id}"


def seed(actor, source_type: str, source_id: int):
    """Предзаполнение из записи или комментария; `None` для чужого типа и невидимого источника."""
    if source_type == "feed.post":
        try:
            post = visibility.visible_posts(actor).get(pk=source_id)
        except Post.DoesNotExist:
            return None
        if post.service:
            return None
        title = post.event_title if post.kind == Post.Kind.EVENT and post.event_title else _first_line(post.text)
        return {"type": source_type, "id": post.pk, "title": title, "text": post.text or "",
                "path": _post_path(post.pk)}
    if source_type == "feed.comment":
        feed_comment = (FeedComment.objects.select_related("comment")
                        .filter(comment_id=source_id, post_id__in=visibility.visible_posts(actor)).first())
        if feed_comment is None:
            return None
        comment = feed_comment.comment
        return {"type": source_type, "id": comment.pk, "title": _first_line(comment.text),
                "text": comment.text, "path": _comment_path(feed_comment.post_id, comment.pk)}
    return None


def brief(viewer, task):
    """Справка об источнике задачи; `None`, если источник удалён или больше не виден зрителю."""
    if task.source_type == "feed.post":
        if not visibility.can_see(viewer.pk, task.source_id):
            return None
        return {"label": POST_LABEL, "path": _post_path(task.source_id)}
    if task.source_type == "feed.comment":
        feed_comment = (FeedComment.objects.filter(comment_id=task.source_id,
                                                   post_id__in=visibility.visible_posts(viewer)).first())
        if feed_comment is None:
            return None
        return {"label": COMMENT_LABEL, "path": _comment_path(feed_comment.post_id, task.source_id)}
    return None


def mark(*, source_type, source_id, task_id, author_id, **extra) -> None:
    """Служебный комментарий «Создана задача №N» в источнике после фиксации задачи (FR-1034).

    Ошибка отметки не откатывает задачу: исключение ловится и пишется в лог с номером задачи.
    """
    try:
        post = _source_post(source_type, source_id)
        if post is None:
            return
        author = User.objects.filter(pk=author_id).first()
        if author is None or not visibility.can_see(author.pk, post.pk):
            return
        url = f"{settings.PORTAL_URL.rstrip('/')}/tasks/{task_id}/"
        comments.add_service(post, author, f"Создана задача №{task_id} — {url}")
    except Exception:  # noqa: BLE001 — отметка не должна ломать создание задачи
        logger.exception("Отметка о задаче из ленты не создана (задача %s)", task_id)


def _source_post(source_type: str, source_id: int):
    if source_type == "feed.post":
        return Post.objects.filter(pk=source_id).first()
    if source_type == "feed.comment":
        feed_comment = FeedComment.objects.select_related("post").filter(comment_id=source_id).first()
        return feed_comment.post if feed_comment is not None else None
    return None


def register() -> None:
    from apps.core import extensions

    extensions.register("task_source_seed", seed)
    extensions.register("task_source_brief", brief)
