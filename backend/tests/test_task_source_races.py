"""T-24008/T-24012: гонки источника и реальный бюджет (SPEC-024, FR-1030, NFR-786, NFR-791).

Окно между проверкой источника и вставкой задачи воспроизводится детерминированно: провайдер реальной
подсистемы вызывается первым, затем источник удаляется или теряет доступ, и создание продолжается.
Допустимый исход — задача с мёртвой ссылкой; частичной записи, аудита или отметки при отказе нет.
"""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core import extensions
from apps.tasks.services import sources, tasks as task_service
from tests import support
from tests import support_feed as fd
from tests import support_messenger as ms

pytestmark = pytest.mark.django_db

POINTS = ("task_source_seed", "task_source_brief")


class _Racing:
    """Подмена провайдера: сначала настоящий ответ, затем действие в окне до вставки задачи."""

    def __init__(self, after, *, source_type: str):
        self.after = after
        self.module_prefix = "apps.feed" if source_type.startswith("feed.") else "apps.messenger"

    def _wrap(self, provider):
        def racing(*args, **kwargs):
            result = provider(*args, **kwargs)
            self.after()
            return result

        return racing

    def __enter__(self):
        self._saved = {point: list(extensions.registered(point)) for point in POINTS}
        for point in POINTS:
            extensions._registry[point] = [
                self._wrap(func) if func.__module__.startswith(self.module_prefix) else func
                for func in self._saved[point]
            ]
        return self

    def __exit__(self, *exc):
        for point in POINTS:
            extensions._registry[point] = self._saved[point]
        return False


class _Plain:
    def __enter__(self):
        self._saved = {point: list(extensions.registered(point)) for point in POINTS}
        for point in POINTS:
            extensions._registry[point] = [func for func in self._saved[point]
                                           if func.__module__.startswith(("apps.feed", "apps.messenger"))]
        return self

    def __exit__(self, *exc):
        for point in POINTS:
            extensions._registry[point] = self._saved[point]
        return False


def _staff(name="Сотрудник"):
    return support.make_employee(full_name=name)


def test_delete_post_during_create_one_outcome():
    author = _staff()
    post = fd.make_post(author)
    Post = support.model("feed.Post")
    with _Racing(lambda: Post.objects.filter(pk=post.pk).delete(), source_type="feed.post"):
        task = sources.create(author, "feed.post", post.pk, assignee=author)
    task.refresh_from_db()
    assert (task.source_type, task.source_id) == ("feed.post", post.pk)
    assert sources.brief(author, task) is None


def test_delete_comment_during_create_one_outcome():
    author = _staff()
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    from apps.feed.services import comments

    with _Racing(lambda: comments.delete(author, comment.pk), source_type="feed.comment"):
        task = sources.create(author, "feed.comment", comment.pk, assignee=author)
    assert sources.brief(author, task) is None


def test_soft_delete_message_during_create_one_outcome():
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    from apps.messenger.services import messages

    with _Racing(lambda: messages.delete(message, first.user), source_type="im.message"):
        task = sources.create(first.user, "im.message", message.pk, assignee=first.user)
    assert sources.brief(first.user, task) is None


def test_membership_revoked_during_create_one_outcome():
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    ChatMember = support.model("messenger.ChatMember")

    with _Racing(lambda: ChatMember.objects.filter(chat=chat, user=first.user).delete(), source_type="im.message"):
        task = sources.create(first.user, "im.message", message.pk, assignee=first.user)
    assert sources.brief(first.user, task) is None


def test_post_hidden_during_create_one_outcome():
    author = _staff()
    other = _staff("Зритель")
    post = fd.make_post(author, to=[author, other])
    Recipient = support.model("feed.Recipient")
    Post = support.model("feed.Post")

    def _hide():
        Post.objects.filter(pk=post.pk).update(to_all=False)
        Recipient.objects.filter(post_id=post.pk).delete()

    viewer = _staff("Третий")
    with _Racing(_hide, source_type="feed.post"):
        task = sources.create(author, "feed.post", post.pk, assignee=author)
    assert sources.brief(viewer, task) is None


def _data_queries(captured):
    return [q["sql"] for q in captured.captured_queries
            if not q["sql"].lstrip().upper().startswith(("SAVEPOINT", "RELEASE", "BEGIN", "COMMIT"))]


def test_creation_query_budget_real_providers():
    """NFR-791: не больше 4 чтений источника + 1 записи аудита (решение владельца, SPEC-024 п. 9)."""
    author = _staff()
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)

    with _Plain(), CaptureQueriesContext(connection) as baseline:
        task_service.create(author, title="Обычная", assignee=author)
    baseline_count = len(_data_queries(baseline))
    for source_type, source_id, actor in (
            ("feed.post", post.pk, author), ("feed.comment", comment.pk, author),
            ("im.message", message.pk, first.user)):
        with CaptureQueriesContext(connection) as captured:
            sources.create(actor, source_type, source_id, assignee=actor)
        delta = len(_data_queries(captured)) - baseline_count
        assert delta <= 5, f"{source_type}: {delta} запросов сверх обычного создания"
