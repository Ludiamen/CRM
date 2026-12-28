"""Срез 046: комментарии к обращениям обратной связи (FR-1314…1321, NFR-911…913)."""
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db
BACKEND = Path(__file__).resolve().parents[1]


def _employee(name="Сотрудник", **extra):
    return support.make_employee(full_name=name, **extra)


def _manager(name="Модератор"):
    return support.make_with_permissions("feedback.manage", full_name=name)


def _item(client, title="Обращение для обсуждения", text="Текст обращения", links=""):
    response = client.post("/feedback/new/", {"kind": "idea", "title": title, "text": text, "links": links})
    assert response.status_code == 302
    return model("feedback.FeedbackItem").objects.get(title=title)


def _add(client, item, text="Первый комментарий"):
    return client.post(f"/feedback/{item.pk}/comments/", {"text": text})


def test_model_and_migration_create_comment_table():
    Comment = model("feedback.FeedbackComment")
    fields = {f.name for f in Comment._meta.get_fields()}
    assert {"item", "author", "text", "created_at", "edited_at", "deleted_at"} <= fields
    assert Comment._meta.default_permissions == ()
    names = {idx.name for idx in Comment._meta.indexes}
    assert "feedback_comment_item_idx" in names
    author = _employee()
    item = model("feedback.FeedbackItem").objects.create(
        author=author, kind="idea", title="Модель", text="Текст")
    comment = Comment.objects.create(item=item, author=author, text="Комментарий")
    assert comment.edited_at is None and comment.deleted_at is None
    assert Comment.objects.filter(item=item).count() == 1


def test_add_comment_validation_ordering_and_card_markup():
    author = _employee("Автор Обращения")
    commenter = _employee("Комментирующий")
    item = _item(support.logged_in(author))
    client = support.logged_in(commenter)
    empty = client.post(f"/feedback/{item.pk}/comments/", {"text": "   "})
    assert empty.status_code == 200
    body = empty.content.decode()
    assert 'data-comment-error="text"' in body and "Напишите комментарий" in body
    assert model("feedback.FeedbackComment").objects.count() == 0
    too_long = client.post(f"/feedback/{item.pk}/comments/", {"text": "я" * 2001})
    assert too_long.status_code == 200
    body = too_long.content.decode()
    assert 'data-comment-error="text"' in body and "2000" in body
    assert model("feedback.FeedbackComment").objects.count() == 0

    first = _add(client, item, "Первый комментарий")
    assert first.status_code == 302
    first_comment = model("feedback.FeedbackComment").objects.get(text="Первый комментарий")
    assert first["Location"] == f"/feedback/{item.pk}/#feedback-comment-{first_comment.pk}"
    second = _add(client, item, "Второй комментарий")
    assert second.status_code == 302
    assert first_comment.pk and first_comment.author_id == commenter.pk
    card = client.get(f"/feedback/{item.pk}/")
    assert card.status_code == 200
    html = card.content.decode()
    assert html.index("Первый комментарий") < html.index("Второй комментарий")
    assert "Комментирующий" in html
    assert f'id="feedback-comment-{first_comment.pk}"' in html
    assert f'data-feedback-comment="{first_comment.pk}"' in html
    assert 'data-comment-form' in html
    assert "Обсуждение" in html
    assert "Комментариев пока нет" not in html


def test_comment_text_escaped_and_anonymous_or_guest_denied():
    author = _employee()
    client = support.logged_in(author)
    item = _item(client)
    marker = "<script>alert(1)</script>"
    response = _add(client, item, marker)
    assert response.status_code == 302
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert marker not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html

    anonymous = support.make_client().post(f"/feedback/{item.pk}/comments/", {"text": "Аноним"})
    assert anonymous.status_code == 302 and "/login/" in anonymous.get("Location", "")
    guest = support.make_employee(totp=False, kind="guest")
    request = RequestFactory().post(f"/feedback/{item.pk}/comments/", {"text": "Гость"})
    request.user = guest
    from apps.feedback.views import comment_add
    with pytest.raises(PermissionDenied):
        comment_add(request, item.pk)
    assert model("feedback.FeedbackComment").objects.count() == 1


def test_author_edits_and_deletes_own_comment_and_deleted_is_grey():
    author = _employee("Автор")
    client = support.logged_in(author)
    item = _item(client)
    _add(client, item, "Исходный текст")
    comment = model("feedback.FeedbackComment").objects.get()
    edited = client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Исправленный текст"})
    assert edited.status_code == 302
    comment.refresh_from_db()
    assert comment.text == "Исправленный текст" and comment.edited_at is not None
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Исправленный текст" in html and "data-comment-edited" in html and "изменено" in html

    bad_edit = client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": ""})
    assert bad_edit.status_code == 200 and 'data-comment-error="text"' in bad_edit.content.decode()
    comment.refresh_from_db()
    assert comment.text == "Исправленный текст"

    removed = client.post(f"/feedback/comments/{comment.pk}/delete/")
    assert removed.status_code == 302
    comment.refresh_from_db()
    assert comment.deleted_at is not None
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Комментарий удалён" in html
    assert "Исправленный текст" not in html
    assert "data-comment-deleted" in html
    assert f'data-comment-edit-form' not in html
    assert client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Ещё"}).status_code == 403
    assert client.post(f"/feedback/comments/{comment.pk}/delete/").status_code == 403


def test_foreign_comment_edit_403_and_moderator_delete_with_audit():
    author = _employee("Автор")
    other = _employee("Другой")
    manager = _manager("Модератор")
    author_client = support.logged_in(author)
    item = _item(author_client)
    other_client = support.logged_in(other)
    _add(other_client, item, "Секретный комментарий")
    comment = model("feedback.FeedbackComment").objects.get()
    assert author_client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Чужое"}).status_code == 403
    assert author_client.post(f"/feedback/comments/{comment.pk}/delete/").status_code == 403
    comment.refresh_from_db()
    assert comment.text == "Секретный комментарий" and comment.deleted_at is None
    card = author_client.get(f"/feedback/{item.pk}/").content.decode()
    assert f'action="/feedback/comments/{comment.pk}/delete/"' not in card

    manager_client = support.logged_in(manager)
    card = manager_client.get(f"/feedback/{item.pk}/").content.decode()
    assert f'action="/feedback/comments/{comment.pk}/delete/"' in card
    assert manager_client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Правка"}).status_code == 403
    deleted = manager_client.post(f"/feedback/comments/{comment.pk}/delete/")
    assert deleted.status_code == 302
    comment.refresh_from_db()
    assert comment.deleted_at is not None
    html = author_client.get(f"/feedback/{item.pk}/").content.decode()
    assert "Секретный комментарий" not in html and "Комментарий удалён" in html
    event = model("core.AuditEvent").objects.get(action="feedback.comment_deleted")
    assert event.actor_id == manager.pk and event.object_type == "feedback.comment"
    assert event.after == {"item": item.pk, "by_moderator": True}
    dump = f"{event.before} {event.after}"
    assert "Секретный комментарий" not in dump and str(item.text) not in dump and "/" not in dump


def test_audit_events_and_labels_have_no_text_or_links():
    from apps.core.services import audit_labels

    author = _employee()
    client = support.logged_in(author)
    item = _item(client, text="Секретный текст обращения", links="/tasks/")
    _add(client, item, "Секретный текст комментария")
    comment = model("feedback.FeedbackComment").objects.get()
    client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Новый секретный текст"})
    client.post(f"/feedback/comments/{comment.pk}/delete/")
    actions = set(model("core.AuditEvent").objects.filter(object_type="feedback.comment")
                  .values_list("action", flat=True))
    assert actions == {"feedback.comment_added", "feedback.comment_edited", "feedback.comment_deleted"}
    for event in model("core.AuditEvent").objects.filter(object_type="feedback.comment"):
        dump = f"{event.before} {event.after}"
        assert "Секретный текст комментария" not in dump
        assert "Новый секретный текст" not in dump
        assert "Секретный текст обращения" not in dump
        assert "/tasks/" not in dump
    labels = audit_labels.extra("actions")
    assert labels["feedback.comment_added"] == "Комментарий добавлен"
    assert labels["feedback.comment_edited"] == "Комментарий изменён"
    assert labels["feedback.comment_deleted"] == "Комментарий удалён"
    assert audit_labels.extra("object_types")["feedback.comment"] == "комментарий обращения"


def test_notification_comment_recipients_no_text_no_duplicates_and_no_self():
    author = support.make_with_permissions("feedback.manage", full_name="Автор Обращения")
    manager1 = _manager("Менеджер Один")
    manager2 = _manager("Менеджер Два")
    commenter = _employee("Комментатор")
    item = _item(support.logged_in(author), title="Заголовок обращения", text="Текст обращения")
    Notification = model("notify.Notification")
    result = _add(support.logged_in(commenter), item, "Текст комментария для уведомления")
    assert result.status_code == 302
    notes = Notification.objects.filter(kind="feedback.comment")
    assert set(notes.values_list("user_id", flat=True)) == {author.pk, manager1.pk, manager2.pk}
    assert notifications_count(notes, author.pk) == 1
    assert notifications_count(notes, manager1.pk) == 1
    assert notifications_count(notes, manager2.pk) == 1
    assert notifications_count(notes, commenter.pk) == 0
    for note in notes:
        assert "Текст комментария для уведомления" not in note.text
        assert "Текст обращения" not in note.text
        assert "Заголовок обращения" not in note.text
        assert note.url == f"/feedback/{item.pk}/"
    # модератор комментирует сам: себе уведомления нет, остальные получают по одному
    notes.delete()
    _add(support.logged_in(manager1), item, "Комментарий модератора")
    notes = Notification.objects.filter(kind="feedback.comment")
    assert notifications_count(notes, manager1.pk) == 0
    assert notifications_count(notes, author.pk) == 1
    assert notifications_count(notes, manager2.pk) == 1
    # автор обращения также модератор — не дублируется
    notes.delete()
    _add(support.logged_in(commenter), item, "Ещё комментарий")
    notes = Notification.objects.filter(kind="feedback.comment")
    assert notifications_count(notes, author.pk) == 1
    # правка и удаление не шлют уведомлений
    count = notes.count()
    comment = model("feedback.FeedbackComment").objects.order_by("-pk").first()
    author_client = support.logged_in(author)
    author_client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Правка"})
    author_client.post(f"/feedback/comments/{comment.pk}/delete/")
    assert Notification.objects.filter(kind="feedback.comment").count() == count


def notifications_count(notes, user_id):
    return notes.filter(user_id=user_id).count()


def test_catalog_has_feedback_comment_kind():
    from apps.notify.services import kinds

    catalog = {kind.code: kind for kind in kinds.catalog()}
    comment = catalog["feedback.comment"]
    assert (comment.title, comment.module, comment.order) == (
        "Новый комментарий к обращению", "Обратная связь", 83)
    assert tuple(comment.default_channels) == ("portal",) and comment.channels is None
    assert len(catalog) == 70


def test_card_query_count_constant_with_many_comments_and_template_clean():
    author = _employee("Автор Нагрузки")
    client = support.logged_in(author)
    item = _item(client)
    authors = [_employee("Комментатор 1"), _employee("Комментатор 2"), _employee("Комментатор 3")]
    now = timezone.now()

    def count_queries():
        client.get(f"/feedback/{item.pk}/")
        seen = []

        def wrapper(execute, sql, params, many, context):
            seen.append(sql)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(wrapper):
            response = client.get(f"/feedback/{item.pk}/")
        assert response.status_code == 200
        return len(seen)

    model("feedback.FeedbackComment").objects.create(item=item, author=authors[0], text="Один", created_at=now)
    one = count_queries()
    model("feedback.FeedbackComment").objects.bulk_create([
        model("feedback.FeedbackComment")(item=item, author=authors[i % 3], text=f"Комментарий {i}",
                                          created_at=now + timedelta(seconds=i + 1))
        for i in range(49)
    ])
    many = count_queries()
    assert one == many, (one, many)
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert html.count("data-feedback-comment=") == 50
    template = (BACKEND / "templates" / "feedback" / "item.html").read_text(encoding="utf-8")
    assert "data-feedback-comments" in template
    assert " style=" not in template and "<script" not in template
    css = (BACKEND / "static" / "feedback" / "feedback.css").read_text(encoding="utf-8")
    for marker in (".feedback-comments", ".feedback-comment", ".feedback-comment-deleted",
                   ".feedback-comment-edit", ".feedback-comment-form"):
        assert marker in css, marker


def test_comment_boundary_2000_accepted_and_2001_refused():
    author = _employee()
    client = support.logged_in(author)
    item = _item(client)
    body = "к" * 2000
    ok = _add(client, item, body)
    assert ok.status_code == 302
    comment = model("feedback.FeedbackComment").objects.get()
    assert len(comment.text) == 2000 and comment.text == body
    bad = _add(client, item, "к" * 2001)
    assert bad.status_code == 200 and 'data-comment-error="text"' in bad.content.decode()
    assert model("feedback.FeedbackComment").objects.count() == 1


def test_comment_routes_csrf_and_missing_objects():
    author = _employee()
    client = support.logged_in(author)
    item = _item(client)
    _add(client, item, "Комментарий")
    comment = model("feedback.FeedbackComment").objects.get()
    # без CSRF-токена POST отклоняется
    csrf_client = support.logged_in(_employee())
    csrf_client.enforce_csrf_checks = True
    refused = csrf_client.post(f"/feedback/{item.pk}/comments/", {"text": "Без токена"})
    assert refused.status_code == 403
    assert model("feedback.FeedbackComment").objects.count() == 1
    # несуществующие обращение и комментарий — 404
    assert client.post("/feedback/999999/comments/", {"text": "Нет"}).status_code == 404
    assert client.post("/feedback/comments/999999/edit/", {"text": "Нет"}).status_code == 404
    assert client.post("/feedback/comments/999999/delete/", {}).status_code == 404
    # комментарий из другого обращения по адресу чужого item — 404/403
    other = _item(client, title="Другое обращение", text="Текст")
    assert client.post(f"/feedback/comments/{comment.pk}/edit/", {"text": "Чужое обращение"}).status_code == 403
    assert client.get(f"/feedback/{other.pk}/").status_code == 200
