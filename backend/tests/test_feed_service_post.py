"""Срез 026, этап 6: служебная запись ленты (SPEC-026, FR-1076)."""
import pytest

from apps.feed.models import Post
from apps.feed.services import posts, task_source, visibility
from tests import support

pytestmark = pytest.mark.django_db


def test_service_post_public_view_and_hidden_author():
    author = support.make_employee(full_name="Технический Автор")
    viewer = support.make_employee(full_name="Читатель")
    post = posts.publish_service(author, "Иван принят на работу")
    assert post.service is True and post.to_all is True
    assert visibility.visible_posts(viewer).filter(pk=post.pk).exists()
    assert visibility.can_edit(author, post) is False
    assert visibility.can_delete(author, post) is False
    client = support.make_client()
    support.login(client, viewer)
    body = client.get("/").content.decode()
    assert "Служебная запись" in body
    assert "Технический Автор" not in body
    assert "Создать задачу" not in body


def test_service_post_not_in_mine_or_author_filter_and_task_blocked():
    author = support.make_employee(full_name="Технический Автор")
    post = posts.publish_service(author, "Иван принят на работу")
    client = support.make_client()
    support.login(client, author)
    assert f'data-post-id="{post.pk}"'.encode() not in client.get("/?f=mine").content
    assert f'data-post-id="{post.pk}"'.encode() not in client.get(f"/?author={author.pk}").content
    assert task_source.seed(author, "feed.post", post.pk) is None


def test_service_post_comments_and_likes_allowed_and_retention_untouched():
    author = support.make_employee()
    viewer = support.make_employee()
    post = posts.publish_service(author, "Иван принят на работу")
    assert visibility.can_comment(viewer, post) is True
    assert visibility.can_edit(viewer, post) is False
    assert post.text == "Иван принят на работу"
