"""Срез 028: «поделиться записью ленты» (SPEC-028, FR-1113…FR-1116, NFR-819)."""
import pytest

from apps.feed.services import share, visibility
from apps.feed.services.errors import FeedError
from tests import support, support_feed

pytestmark = pytest.mark.django_db


def _people():
    author, other, outsider = support.make_employee(full_name="Автор"), support.make_employee(
        full_name="Новый Получатель"), support.make_employee(full_name="Посторонний")
    post = support_feed.make_post(author, to=[author], text="Запись для пересылки")
    return author, other, outsider, post


def test_share_adds_new_recipient_and_notifies_only_new():
    """FR-1113…FR-1116: новый адресат, уведомление только ему, журнал без текста."""
    author, other, outsider, post = _people()
    assert not visibility.can_see(other.pk, post.pk)
    changed = share.share(post, author, [f"p{other.pk}"])
    assert changed == {other.pk}
    assert visibility.can_see(other.pk, post.pk)
    notification = support.model("notify.Notification").objects.get(user=other, kind="feed.for_you")
    assert f"/feed/{post.pk}/" in notification.url and "Запись для пересылки" in notification.text
    assert not support.model("notify.Notification").objects.filter(user=author, kind="feed.for_you").exists()
    event = support.model("core.AuditEvent").objects.get(action="feed.shared")
    assert event.after == {"units": [], "users": [other.pk]} and "пересылки" not in str(event.after)
    # автор, дата и текст не изменились
    post.refresh_from_db()
    assert post.author_id == author.pk and post.text == "Запись для пересылки"


def test_repeat_and_already_covered_are_idempotent():
    """NFR-819, FR-1114: повтор и уже входивший получатель не дают дублей и уведомлений."""
    author, other, _, post = _people()
    share.share(post, author, [f"p{other.pk}"])
    count = support.model("notify.Notification").objects.filter(kind="feed.for_you").count()
    assert share.share(post, author, [f"p{other.pk}"]) == set()
    assert support.model("notify.Notification").objects.filter(kind="feed.for_you").count() == count
    assert share.share(post, author, [f"p{author.pk}"]) == set()


def test_to_all_empty_and_outsider_refused():
    """FR-1113/1114: «всем» не делится, пустой выбор отклоняется, не видящий запись — отказ."""
    author, other, outsider, post = _people()
    with pytest.raises(FeedError) as error:
        share.share(post, author, [])
    assert error.value.code
    all_post = support_feed.make_post(author, to="all", text="Всем")
    with pytest.raises(FeedError) as error:
        share.share(all_post, author, [f"p{other.pk}"])
    assert error.value.code == "share_all"
    with pytest.raises(FeedError):
        share.share(post, outsider, [f"p{other.pk}"])