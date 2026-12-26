"""Срез 045: очередь backlog, модерация, уведомления и аудит (FR-1306, FR-1307, FR-1310, FR-1311, NFR-910)."""
import pytest

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _create(client, title="Обращение", text="Секретный текст обращения", kind="idea", links="/tasks/"):
    response = client.post("/feedback/new/", {"kind": kind, "title": title, "text": text, "links": links})
    assert response.status_code == 302
    return model("feedback.FeedbackItem").objects.get(title=title)


def test_moderator_changes_status_release_and_audit_has_no_text_or_links():
    author, manager = support.make_employee(full_name="Автор Замечания"), support.make_with_permissions("feedback.manage")
    author_client = support.logged_in(author)
    item = _create(author_client)
    client = support.logged_in(manager)
    response = client.post(f"/feedback/{item.pk}/moderate/", {"status": "accepted", "release_label": "2027.1"})
    assert response.status_code == 302
    item.refresh_from_db()
    assert (item.status, item.release_label) == ("accepted", "2027.1")
    event = model("core.AuditEvent").objects.filter(action="feedback.item_status_changed").latest("pk")
    assert event.actor_id == manager.pk and event.object_type == "feedback.item" and event.object_id == str(item.pk)
    dump = f"{event.before} {event.after}"
    assert "Секретный текст" not in dump and "/tasks/" not in dump and "2027.1" in dump
    from apps.core.services import audit_labels

    labels = audit_labels.extra("actions")
    assert labels["feedback.item_status_changed"] and labels["feedback.item_reordered"]
    html = client.get("/feedback/backlog/").content.decode()
    assert "Обращение" in html and "Релиз 2027.1" in html
    card = author_client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Принято" in card and "Релиз 2027.1" in card


def test_invalid_status_and_release_over_limit_rejected_with_flash():
    manager = support.make_with_permissions("feedback.manage")
    author = support.make_employee()
    item = _create(support.logged_in(author))
    client = support.logged_in(manager)
    same = client.post(f"/feedback/{item.pk}/moderate/", {"status": "new", "release_label": "2028.1"})
    assert same.status_code == 302
    assert model("core.AuditEvent").objects.filter(action="feedback.item_moderated").exists()
    item.refresh_from_db()
    assert item.release_label == "2028.1"
    bad_status = client.post(f"/feedback/{item.pk}/moderate/", {"status": "unknown", "release_label": ""})
    assert bad_status.status_code == 302
    item.refresh_from_db()
    assert item.status == "new"
    bad_release = client.post(f"/feedback/{item.pk}/moderate/", {"status": "new", "release_label": "x" * 101})
    assert bad_release.status_code == 302
    item.refresh_from_db()
    assert item.release_label == "2028.1"


def test_move_up_down_preserves_order_and_audits():
    manager = support.make_with_permissions("feedback.manage")
    author = support.make_employee()
    client = support.logged_in(manager)
    first = _create(support.logged_in(author), title="Первое", text="1")
    second = _create(support.logged_in(author), title="Второе", text="2")
    third = _create(support.logged_in(author), title="Третье", text="3")
    ordered = list(model("feedback.FeedbackItem").objects.filter(status="new").order_by("rank", "pk")
                   .values_list("title", flat=True))
    assert ordered == ["Первое", "Второе", "Третье"]
    assert client.post(f"/feedback/{third.pk}/move/", {"direction": "up"}).status_code == 302
    ordered = list(model("feedback.FeedbackItem").objects.filter(status="new").order_by("rank", "pk")
                   .values_list("title", flat=True))
    assert ordered == ["Первое", "Третье", "Второе"]
    assert client.post(f"/feedback/{first.pk}/move/", {"direction": "down"}).status_code == 302
    ordered = list(model("feedback.FeedbackItem").objects.filter(status="new").order_by("rank", "pk")
                   .values_list("title", flat=True))
    assert ordered == ["Третье", "Первое", "Второе"]
    assert model("core.AuditEvent").objects.filter(action="feedback.item_reordered").count() == 2
    public = client.get("/feedback/?sort=rank").content.decode()
    assert public.index("Третье") < public.index("Первое") < public.index("Второе")


def test_backlog_filters_by_status_and_release():
    manager = support.make_with_permissions("feedback.manage")
    author_client = support.logged_in(support.make_employee())
    accepted = _create(author_client, title="Принятое", text="1")
    other = _create(author_client, title="Новое другое", text="2")
    accepted.status, accepted.release_label = "accepted", "2027.2"
    accepted.save(update_fields=["status", "release_label"])
    client = support.logged_in(manager)
    html = client.get("/feedback/backlog/?status=accepted&release=2027.2").content.decode()
    assert "Принятое" in html and "Новое другое" not in html
    html = client.get("/feedback/backlog/?release=нет-такого").content.decode()
    assert "data-feedback-backlog-empty" in html


def test_notifications_status_to_author_and_new_to_managers_without_duplicates():
    author, manager, other_manager = (
        support.make_employee(full_name="Автор Уведомлений"),
        support.make_with_permissions("feedback.manage", full_name="Менеджер Один"),
        support.make_with_permissions("feedback.manage", full_name="Менеджер Два"),
    )
    item = _create(support.logged_in(author), title="Идея для уведомления", text="Тайный текст идеи")
    Notification = model("notify.Notification")
    assert Notification.objects.filter(user=manager, kind="feedback.new").count() == 1
    assert Notification.objects.filter(user=other_manager, kind="feedback.new").count() == 1
    assert Notification.objects.filter(user=author, kind="feedback.new").count() == 0
    note = Notification.objects.get(user=manager, kind="feedback.new")
    assert "Тайный текст идеи" not in note.text and "Идея для уведомления" not in note.text
    client = support.logged_in(manager)
    client.post(f"/feedback/{item.pk}/moderate/", {"status": "review", "release_label": ""})
    status_notes = Notification.objects.filter(user=author, kind="feedback.status")
    assert status_notes.count() == 1
    assert "Тайный текст идеи" not in status_notes.first().text
    assert status_notes.first().url == f"/feedback/{item.pk}/"
    # тот же статус ещё раз — нового уведомления автору нет
    client.post(f"/feedback/{item.pk}/moderate/", {"status": "review", "release_label": "2027.3"})
    assert status_notes.count() == 1
    # автор с правом сам меняет статус своего обращения — уведомления себе нет
    own = _create(client, title="Своё менеджера", text="Свой текст")
    Notification.objects.filter(user=manager, kind="feedback.new").delete()
    client.post(f"/feedback/{own.pk}/moderate/", {"status": "done", "release_label": ""})
    assert Notification.objects.filter(user=manager, kind="feedback.status").count() == 0
    assert Notification.objects.filter(user=manager, kind="feedback.new").count() == 0


def test_backlog_has_selection_form_for_polls():
    manager = support.make_with_permissions("feedback.manage")
    client = support.logged_in(manager)
    _create(support.logged_in(support.make_employee()), title="Для опроса", text="Текст")
    html = client.get("/feedback/backlog/").content.decode()
    assert 'action="/feedback/polls/new/"' in html
    assert 'name="ids"' in html and 'form="feedback-poll-select-form"' in html
