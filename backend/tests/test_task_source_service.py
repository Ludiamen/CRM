"""T-24006/T-24007: сервис источника задачи (SPEC-024, FR-1029…FR-1032, FR-1036, NFR-786, NFR-791).

Провайдеры подменяются тестовыми функциями в пустом реестре точек: так проверяется диспетчеризация, копия,
ПДн, атомарность и аудит без импорта ленты и мессенджера.
"""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core import events, extensions
from apps.tasks.services import sources, tasks as task_service
from tests import support
from tests.support_kb import email_of, phone_of

pytestmark = pytest.mark.django_db


def _feed_seed(actor, source_type, source_id):
    if source_type not in ("feed.post", "feed.comment"):
        return None
    return {"type": source_type, "id": source_id, "title": "Слово коллеги",
            "text": "Нужно поправить доступ к папке.", "path": f"/feed/{source_id}/"}


def _im_seed(actor, source_type, source_id):
    if source_type != "im.message":
        return None
    return {"type": source_type, "id": source_id, "title": "Сообщение в чате",
            "text": "Смотри вложение в задаче.", "path": f"/messenger/chats/1/#m{source_id}"}


class _Registry:
    """Подмена провайдеров точек источника на время теста; остальные точки не трогаются."""

    POINTS = ("task_source_seed", "task_source_brief")

    def __enter__(self):
        self._saved = {point: list(extensions.registered(point)) for point in self.POINTS}
        for point in self.POINTS:
            extensions._registry[point] = []
        return extensions

    def __exit__(self, *exc):
        for point in self.POINTS:
            extensions._registry[point] = self._saved[point]
        return False


def _user(name="Сотрудник"):
    return support.make_employee(full_name=name)


def test_seed_requires_visible_source():
    with _Registry() as ext:
        ext.register("task_source_seed", lambda actor, source_type, source_id: None)
        actor = _user()
        assert sources.seed(actor, "feed.post", 1) is None


def test_provider_dispatch_both_orders_and_disabled_module():
    actor = _user()
    for order in ((_feed_seed, _im_seed), (_im_seed, _feed_seed)):
        with _Registry() as ext:
            for provider in order:
                ext.register("task_source_seed", provider)
            assert sources.seed(actor, "feed.post", 7)["type"] == "feed.post"
            assert sources.seed(actor, "feed.comment", 8)["type"] == "feed.comment"
            assert sources.seed(actor, "im.message", 9)["type"] == "im.message"
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        assert sources.seed(actor, "im.message", 9) is None


def test_unknown_type_rejected():
    actor = _user()
    assert sources.seed(actor, "feed.unknown", 1) is None
    with _Registry():
        with pytest.raises(sources.SourceError) as error:
            sources.create(actor, "feed.unknown", 1, title="Задача", assignee=actor)
    assert error.value.code == "source_type"


def test_copy_title_event_and_first_line():
    title, _ = sources.copy_fields({"type": "feed.post", "title": "Заголовок события", "path": "/feed/1/"})
    assert title == "Заголовок события"
    long_title = " ".join(["слово"] * 100)
    title, _ = sources.copy_fields({"type": "feed.post", "title": long_title, "path": "/feed/1/"})
    assert len(title) <= 300 and title.endswith("…")


def test_copy_description_absolute_url_and_limit():
    _, description = sources.copy_fields({"type": "feed.post", "title": "Т", "text": "Текст", "path": "/feed/1/"})
    first, _, rest = description.partition("\n\n")
    assert first.startswith("http") and first.endswith("/feed/1/") and rest == "Текст"

    big = "а" * 12_000
    _, description = sources.copy_fields({"type": "feed.post", "title": "Т", "text": big, "path": "/feed/1/"})
    assert len(description) <= sources.DESCRIPTION_LIMIT and description.endswith("…")


def test_copy_boundary_values():
    url = sources.absolute("/feed/1/")
    exact_title = "я" * 300
    title, _ = sources.copy_fields({"type": "feed.post", "title": exact_title, "path": "/feed/1/"})
    assert title == exact_title
    title, _ = sources.copy_fields({"type": "feed.post", "title": "я" * 301, "path": "/feed/1/"})
    assert len(title) == 300 and title.endswith("…")

    exact_text = "б" * (sources.DESCRIPTION_LIMIT - len(url) - 2)
    _, description = sources.copy_fields({"type": "feed.post", "title": "Т", "text": exact_text, "path": "/feed/1/"})
    assert len(description) == sources.DESCRIPTION_LIMIT and not description.endswith("…")
    _, description = sources.copy_fields({"type": "feed.post", "title": "Т", "text": exact_text + "б",
                                          "path": "/feed/1/"})
    assert len(description) == sources.DESCRIPTION_LIMIT and description.endswith("…")


def _path_with_absolute_len(length: int) -> str:
    base = len(sources.absolute("/"))
    return "/" + "х" * (length - base)


def test_huge_address_rejected_not_truncated():
    with pytest.raises(sources.SourceError) as error:
        sources.copy_fields({"type": "feed.post", "title": "Т", "text": "Текст",
                             "path": "/" + "х" * 12_000})
    assert error.value.code == "source_too_long"
    with pytest.raises(sources.SourceError):
        sources.copy_fields({"type": "feed.post", "title": "Т", "text": "Текст",
                             "path": _path_with_absolute_len(sources.DESCRIPTION_LIMIT - 3)})


def test_address_of_maximum_length_kept_whole():
    _, description = sources.copy_fields({"type": "feed.post", "title": "Т", "text": "б" * 12_000,
                                          "path": _path_with_absolute_len(sources.DESCRIPTION_LIMIT - 4)})
    assert len(description) == sources.DESCRIPTION_LIMIT
    assert description.startswith(sources.absolute(_path_with_absolute_len(sources.DESCRIPTION_LIMIT - 4)))
    assert description.endswith("…")


def test_source_id_boundary_one():
    actor = _user()
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        task = sources.create(actor, "feed.post", 1, assignee=actor)
    assert task.source_id == 1


def test_fallback_titles_by_type():
    for source_type in ("feed.post", "feed.comment", "im.message"):
        title, _ = sources.copy_fields({"type": source_type, "title": "", "path": "/"})
        assert title == sources.DEFAULT_TITLES[source_type]


def test_pdn_in_title_and_event_title_blocked():
    actor = _user()
    for title in (email_of(), phone_of()):
        with _Registry() as ext:
            ext.register("task_source_seed", lambda a, t, i, title=title: {
                "type": "feed.post", "id": 1, "title": title, "text": "Текст", "path": "/feed/1/"})
            with pytest.raises(sources.SourceError) as error:
                sources.create(actor, "feed.post", 1, assignee=actor)
            assert error.value.code == "source_pdn"
            assert not support.model("tasks.Task").objects.exists()


def test_pdn_beyond_truncation_blocked():
    actor = _user()
    text = "а" * 12_000 + " " + phone_of()
    with _Registry() as ext:
        ext.register("task_source_seed", lambda a, t, i: {
            "type": "feed.post", "id": 1, "title": "Т", "text": text, "path": "/feed/1/"})
        with pytest.raises(sources.SourceError) as error:
            sources.create(actor, "feed.post", 1, assignee=actor)
        assert error.value.code == "source_pdn"


def test_create_is_atomic_on_failure():
    actor = _user()
    other = _user("Другой")
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with pytest.raises(Exception):
            sources.create(actor, "feed.post", 3, assignee=other)
    assert not support.model("tasks.Task").objects.exists()
    assert not support.model("core.AuditEvent").objects.filter(action="tasks.source_created").exists()


def test_failure_leaves_no_audit_notification_or_mark(monkeypatch):
    actor = _user()
    other = _user("Другой")
    published = []
    monkeypatch.setattr(events, "publish", lambda *a, **k: published.append((a, k)))
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with pytest.raises(Exception):
            sources.create(actor, "feed.post", 4, assignee=other)
    assert not support.model("tasks.Task").objects.exists()
    assert not support.model("core.AuditEvent").objects.filter(action="tasks.source_created").exists()
    assert all(a[0] != "tasks.task_source_created" for a, _ in published)


def test_source_event_after_commit(django_capture_on_commit_callbacks):
    from apps.core import events
    from apps.tasks.services import events as task_events

    actor = _user()
    published = []

    def _spy(**payload):
        published.append(payload)

    events.subscribe(task_events.TASK_SOURCE_CREATED, _spy)
    try:
        with _Registry() as ext:
            ext.register("task_source_seed", _feed_seed)
            with django_capture_on_commit_callbacks(execute=False) as callbacks:
                task = sources.create(actor, "feed.post", 20, assignee=actor)
        assert published == [], "событие не должно уходить до фиксации транзакции"
        for callback in callbacks:
            callback()
    finally:
        events.unsubscribe(task_events.TASK_SOURCE_CREATED, _spy)
    assert len(published) == 1
    payload = published[0]
    assert (payload["source_type"], payload["source_id"], payload["task_id"], payload["author_id"]) == (
        "feed.post", 20, task.pk, actor.pk)


def test_late_failure_after_task_insert_rolls_back_all(monkeypatch):
    from tests import support_org

    unit = support_org.make_unit("Отдел источника")
    actor = support.make_with_permissions("tasks.use", "tasks.assign", full_name="Руководитель")
    support_org.make_member(actor, unit, mark="head")
    assignee = support.make_employee(full_name="Исполнитель отдела")
    support_org.make_member(assignee, unit)

    real_record = sources.audit.record

    def _record(action, *args, **kwargs):
        if action == "tasks.source_created":
            raise RuntimeError("сбой аудита источника")
        return real_record(action, *args, **kwargs)

    monkeypatch.setattr(sources.audit, "record", _record)
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with pytest.raises(RuntimeError):
            sources.create(actor, "feed.post", 21, assignee=assignee)
    assert not support.model("tasks.Task").objects.exists()
    assert not support.model("notify.Notification").objects.filter(user=assignee).exists()
    assert not support.model("core.AuditEvent").objects.filter(action="tasks.source_created").exists()


def test_source_audit_has_type_and_id_without_text():
    actor = _user()
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        task = sources.create(actor, "feed.post", 5, assignee=actor)
    Audit = support.model("core.AuditEvent")
    record = Audit.objects.get(action="tasks.source_created", object_id=str(task.pk))
    assert record.after == {"source_type": "feed.post", "source_id": 5}
    assert "Слово коллеги" not in str(record.after) and "папке" not in str(record.after)


def test_source_written_in_first_task_insert():
    actor = _user()
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        task = sources.create(actor, "feed.post", 6, assignee=actor)
    task.refresh_from_db()
    assert (task.source_type, task.source_id) == ("feed.post", 6)


def test_no_task_file_or_attachment_link():
    actor = _user()
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        task = sources.create(actor, "feed.post", 7, assignee=actor)
    assert task.files.count() == 0


def test_observers_not_copied_from_source():
    actor = _user()
    observer = _user("Наблюдатель")
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        task = sources.create(actor, "feed.post", 8, assignee=actor, members=(observer,))
    assert {m.user_id for m in task.members.all()} == {observer.pk}


def test_assignee_rules_unchanged():
    actor = _user()
    other = _user("Другой")
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with pytest.raises(Exception):
            sources.create(actor, "feed.post", 9, assignee=other)
        self_task = sources.create(actor, "feed.post", 9, assignee=actor)
    assert self_task.assignee_id == actor.pk


def test_archive_group_rejected():
    from apps.groups.services import groups as group_service

    owner = support.make_admin()
    group = group_service.create(owner, title="Архивная")
    group_service.archive(owner, group)
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with pytest.raises(Exception):
            sources.create(owner, "feed.post", 10, assignee=owner, group=group)


def _data_queries(captured) -> list:
    """SQL к данным без команд транзакции: они учитываются отдельной строкой протокола."""
    return [q["sql"] for q in captured.captured_queries
            if not q["sql"].lstrip().upper().startswith(("SAVEPOINT", "RELEASE", "BEGIN", "COMMIT"))]


def test_creation_query_budget_by_type():
    """Unit-оболочка: тестовый провайдер без SQL добавляет только запись аудита (NFR-791)."""
    actor = _user()
    with _Registry() as ext:
        ext.register("task_source_seed", _feed_seed)
        with CaptureQueriesContext(connection) as baseline:
            task_service.create(actor, title="Обычная", assignee=actor)
        with CaptureQueriesContext(connection) as with_source:
            sources.create(actor, "feed.post", 11, assignee=actor)
    assert len(_data_queries(with_source)) - len(_data_queries(baseline)) <= 1
