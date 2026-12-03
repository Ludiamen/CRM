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


@pytest.mark.django_db
def test_delete_post_during_create_one_outcome():
    author = _staff()
    post = fd.make_post(author)
    Post = support.model("feed.Post")
    with _Racing(lambda: Post.objects.filter(pk=post.pk).delete(), source_type="feed.post"):
        task = sources.create(author, "feed.post", post.pk, assignee=author)
    task.refresh_from_db()
    assert (task.source_type, task.source_id) == ("feed.post", post.pk)
    assert sources.brief(author, task) is None


@pytest.mark.django_db
def test_delete_comment_during_create_one_outcome():
    author = _staff()
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    from apps.feed.services import comments

    with _Racing(lambda: comments.delete(author, comment.pk), source_type="feed.comment"):
        task = sources.create(author, "feed.comment", comment.pk, assignee=author)
    assert sources.brief(author, task) is None


@pytest.mark.django_db
def test_soft_delete_message_during_create_one_outcome():
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    from apps.messenger.services import messages

    with _Racing(lambda: messages.delete(message, first.user), source_type="im.message"):
        task = sources.create(first.user, "im.message", message.pk, assignee=first.user)
    assert sources.brief(first.user, task) is None


@pytest.mark.django_db
def test_membership_revoked_during_create_one_outcome():
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    ChatMember = support.model("messenger.ChatMember")

    with _Racing(lambda: ChatMember.objects.filter(chat=chat, user=first.user).delete(), source_type="im.message"):
        task = sources.create(first.user, "im.message", message.pk, assignee=first.user)
    assert sources.brief(first.user, task) is None


@pytest.mark.django_db
def test_author_access_lost_during_create_one_outcome():
    owner = _staff("Автор записи")
    actor = _staff("Создатель задачи")
    post = fd.make_post(owner, to=[owner, actor])
    Recipient = support.model("feed.Recipient")
    Post = support.model("feed.Post")

    def _revoke_actor():
        Post.objects.filter(pk=post.pk).update(to_all=False)
        Recipient.objects.filter(post_id=post.pk, user_id=actor.pk).delete()
        Recipient.objects.filter(post_id=post.pk, user_id=owner.pk).update(via="to")

    with _Racing(_revoke_actor, source_type="feed.post"):
        task = sources.create(actor, "feed.post", post.pk, assignee=actor)
    assert sources.brief(actor, task) is None


def _data_queries(captured):
    return [q["sql"] for q in captured.captured_queries
            if not q["sql"].lstrip().upper().startswith(("SAVEPOINT", "RELEASE", "BEGIN", "COMMIT"))]


@pytest.mark.django_db
def test_creation_query_budget_real_providers(django_capture_on_commit_callbacks):
    """NFR-791 по протоколу: 4 чтения источника + 1 запись аудита; команды транзакции и callbacks — отдельно."""
    author = _staff()
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    audit_sql = 'INSERT INTO "core_auditevent"'

    with _Plain():
        for source_type, source_id, actor in (
                ("feed.post", post.pk, author), ("feed.comment", comment.pk, author),
                ("im.message", message.pk, first.user)):
            with CaptureQueriesContext(connection) as baseline:
                task_service.create(actor, title="Обычная", assignee=actor)
            baseline_data = _data_queries(baseline)
            with django_capture_on_commit_callbacks(execute=False) as callbacks:
                with CaptureQueriesContext(connection) as captured:
                    task = sources.create(actor, source_type, source_id, assignee=actor)
            assert callbacks, f"{source_type}: событие не отложено до фиксации"
            data = _data_queries(captured)
            audits = [sql for sql in data if sql.startswith(audit_sql)]
            source_audits = [sql for sql in audits if "tasks.source_created" in sql]
            assert len(source_audits) == 1, f"{source_type}: записей аудита источника {len(source_audits)}"
            def _selects(sqls):
                return [sql for sql in sqls if sql.lstrip().upper().startswith("SELECT")]

            reads_delta = len(_selects(data)) - len(_selects(baseline_data))
            assert reads_delta <= 4, f"{source_type}: {reads_delta} чтений источника сверх обычного создания"
            source_audits = [sql for sql in data if sql.startswith(audit_sql) and "tasks.source_created" in sql]
            assert len(source_audits) == 1, f"{source_type}: записей аудита источника {len(source_audits)}"
            transaction_commands = len(captured.captured_queries) - len(data)
            assert transaction_commands >= 2, f"{source_type}: команды транзакции не учтены отдельно"
            before_marks = support.model("feed.FeedComment").objects.filter(service=True).count()
            before_system = support.model("messenger.Message").objects.filter(is_system=True).count()
            with CaptureQueriesContext(connection) as callback_sql:
                for callback in callbacks:
                    callback()
            after_marks = support.model("feed.FeedComment").objects.filter(service=True).count()
            after_system = support.model("messenger.Message").objects.filter(is_system=True).count()
            if source_type.startswith("feed."):
                assert after_marks == before_marks + 1, f"{source_type}: фаза callbacks не создала ровно одну отметку"
                mark = support.model("feed.FeedComment").objects.filter(service=True).order_by("-pk").first()
                assert support.model("core.Comment").objects.get(pk=mark.pk).text.count(f"№{task.pk}") == 1
            else:
                assert after_system == before_system + 1, f"{source_type}: фаза callbacks не создала ровно одну запись"
                system = support.model("messenger.Message").objects.filter(is_system=True).order_by("-pk").first()
                assert system.chat_id == chat.pk and f"№{task.pk}" in system.text
            callback_queries = _data_queries(callback_sql)
            assert callback_queries, f"{source_type}: фаза callbacks без SQL — отметить нечего"


def _real_db(django_db_setup, django_db_blocker):
    from django.db import transaction

    with django_db_blocker.unblock():
        marks = {}
        for label in ("core.Comment", "feed.FeedComment", "messenger.Message", "messenger.Chat",
                      "feed.Post", "tasks.Task", "core.AuditEvent", "notify.Notification", "core.User"):
            model = support.model(label)
            marks[label] = model.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        yield
        with transaction.atomic(using="migrate"):
            for label in ("messenger.Message", "messenger.Chat", "core.Comment", "feed.FeedComment",
                          "feed.Post", "tasks.Task", "core.AuditEvent", "notify.Notification", "core.User"):
                model = support.model(label)
                model.objects.using("migrate").filter(pk__gt=marks[label]).delete()


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    yield from _real_db(django_db_setup, django_db_blocker)


def _race_create(real_db, *, source_type, make_source, delete_source, actor):
    import threading

    from django.db import close_old_connections, connections

    source_id = make_source()
    ready = threading.Event()
    deleted = threading.Event()
    providers = list(extensions.registered("task_source_seed"))
    prefix = "apps.feed" if source_type.startswith("feed.") else "apps.messenger"
    provider = next(func for func in providers if func.__module__.startswith(prefix))

    def racing(*args, **kwargs):
        result = provider(*args, **kwargs)
        ready.set()
        if not deleted.wait(15):
            raise TimeoutError("барьер гонки не снят")
        return result

    saved = list(providers)
    extensions._registry["task_source_seed"] = [racing if func is provider else func for func in providers]
    errors = []
    result = {}
    thread = None
    timed_out = False

    def creator():
        close_old_connections()
        try:
            result["task"] = sources.create(actor, source_type, source_id, assignee=actor)
        except Exception as exc:  # noqa: BLE001 — исход фиксируется в тесте
            errors.append(exc)
        finally:
            connections.close_all()

    try:
        thread = threading.Thread(target=creator, daemon=True)
        thread.start()
        assert ready.wait(20), "провайдер не дошёл до окна гонки"
        delete_source(source_id)
        deleted.set()
    finally:
        deleted.set()
        if thread is not None:
            thread.join(25)
            timed_out = thread.is_alive()
        extensions._registry["task_source_seed"] = saved
    assert not timed_out, "создание задачи не завершилось за 25 с: поток остался жив"
    assert not errors, errors
    task = result["task"]
    task.refresh_from_db()
    assert (task.source_type, task.source_id) == (source_type, source_id)
    return task


def test_concurrent_delete_post_and_create_one_outcome(real_db):
    author = _staff("Гонка записи")
    post = fd.make_post(author)

    def _delete(post_id):
        support.model("feed.Post").objects.filter(pk=post_id).delete()

    task = _race_create(real_db, source_type="feed.post", make_source=lambda: post.pk,
                        delete_source=_delete, actor=author)
    assert sources.brief(author, task) is None


def test_concurrent_delete_comment_and_create_one_outcome(real_db):
    from apps.feed.services import comments

    author = _staff("Гонка комментария")
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    task = _race_create(real_db, source_type="feed.comment", make_source=lambda: comment.pk,
                        delete_source=lambda comment_id: comments.delete(author, comment_id), actor=author)
    assert sources.brief(author, task) is None


def test_concurrent_delete_message_and_create_one_outcome(real_db):
    from apps.messenger.services import messages

    first = ms.make_user(full_name="Гонка сообщения")
    second = ms.make_user(full_name="Второй участник")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    task = _race_create(real_db, source_type="im.message", make_source=lambda: message.pk,
                        delete_source=lambda message_id: messages.delete(
                            support.model("messenger.Message").objects.get(pk=message_id), first.user),
                        actor=first.user)
    assert sources.brief(first.user, task) is None


def test_concurrent_membership_revoked_and_create_one_outcome(real_db):
    first = ms.make_user(full_name="Гонка участия")
    second = ms.make_user(full_name="Второй участник")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    ChatMember = support.model("messenger.ChatMember")
    task = _race_create(
        real_db, source_type="im.message", make_source=lambda: message.pk,
        delete_source=lambda _id: ChatMember.objects.filter(chat=chat, user=first.user).delete(),
        actor=first.user)
    assert sources.brief(first.user, task) is None


def test_concurrent_access_revoked_and_create_one_outcome(real_db):
    owner = _staff("Автор доступа")
    actor = _staff("Гонка доступа")
    post = fd.make_post(owner, to=[owner, actor])
    Recipient = support.model("feed.Recipient")
    Post = support.model("feed.Post")

    def _revoke(_post_id):
        Post.objects.filter(pk=post.pk).update(to_all=False)
        Recipient.objects.filter(post_id=post.pk, user_id=actor.pk).delete()

    task = _race_create(real_db, source_type="feed.post", make_source=lambda: post.pk,
                        delete_source=_revoke, actor=actor)
    assert sources.brief(actor, task) is None


def test_real_commit_runs_event_and_mark(real_db):
    """Настоящий commit: шина вызывает подписчика, отметка в ленте создаётся без тестовой транзакции."""
    author = _staff("Фиксация")
    post = fd.make_post(author)
    with _Plain():
        task = sources.create(author, "feed.post", post.pk, assignee=author)
    from apps.feed.services import comments

    marks = [c for c in comments.list_for(post) if getattr(c, "service", False)]
    assert len(marks) == 1 and f"№{task.pk}" in marks[0].text
