"""Цель личного избранного «запись ленты» (PLAN-027, FR-1079)."""
from apps.core import extensions


def _resolve(user, post_id: int):
    from apps.feed.models import Post
    from apps.feed.services import visibility

    post = Post.objects.filter(pk=post_id).first()
    if post is None or not visibility.can_see(user.pk, post.pk):
        return None
    if post.kind == Post.Kind.EVENT and post.event_title:
        title = post.event_title
    else:
        text = " ".join((post.text or "").split())
        title = text[:80] or "Запись ленты"
    return title, f"/feed/{post.pk}/"


def favorite_targets() -> list:
    return [extensions.FavoriteTarget(key="feed_post", title="Запись ленты", resolve=_resolve)]
