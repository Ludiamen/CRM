"""Срез 045: страницы и службы обращений, ссылки, правка, фильтры и права (FR-1301…1303, FR-1306, FR-1307)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _employee(**extra):
    return support.make_employee(**extra)


def _manager(**extra):
    return support.make_with_permissions("feedback.manage", **extra)


def _create(client, **fields):
    data = {"kind": "idea", "title": "Улучшить отчёты", "text": "Хочу графики и фильтры", "links": "/tasks/"}
    data.update(fields)
    return client.post("/feedback/new/", data)


def test_list_page_available_to_employee_with_filters_and_empty_state():
    employee = _employee()
    client = support.logged_in(employee)
    page = client.get("/feedback/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "data-feedback-empty" in html and "Обратная связь" in html
    assert 'href="/feedback/new/' in html


def test_new_form_prefills_internal_page_link_and_ignores_unsafe():
    employee = _employee()
    client = support.logged_in(employee)
    html = client.get("/feedback/new/?page=/tasks/").content.decode()
    assert '<textarea class="form-control" id="id_links" name="links"' in html
    assert "/tasks/" in html
    unsafe = client.get("/feedback/new/?page=javascript:alert(1)").content.decode()
    assert "javascript:alert" not in unsafe


def test_create_requires_title_and_text_with_field_errors():
    employee = _employee()
    client = support.logged_in(employee)
    bad = _create(client, title="")
    assert bad.status_code == 200
    body = bad.content.decode()
    assert 'data-feedback-error="title"' in body
    assert model("feedback.FeedbackItem").objects.count() == 0
    too_short = _create(client, title="аб")
    assert too_short.status_code == 200 and "data-feedback-error=\"title\"" in too_short.content.decode()
    empty_text = _create(client, text="   ")
    assert empty_text.status_code == 200 and "data-feedback-error=\"text\"" in empty_text.content.decode()
    assert model("feedback.FeedbackItem").objects.count() == 0


def test_create_item_appears_in_list_and_mine_filter():
    author, other = _employee(full_name="Автор Обращения"), _employee(full_name="Другой Сотрудник")
    client = support.logged_in(author)
    response = _create(client, links="/tasks/\n/tasks/?page=2")
    assert response.status_code == 302
    item = model("feedback.FeedbackItem").objects.get()
    assert response["Location"] == f"/feedback/{item.pk}/"
    assert item.author_id == author.pk and item.rank == 1
    assert list(item.links.values_list("url", flat=True)) == ["/tasks/", "/tasks/?page=2"]
    html = client.get("/feedback/").content.decode()
    assert "Улучшить отчёты" in html and "data-support-count=\"0\"" in html
    other_client = support.logged_in(other)
    _create(other_client, title="Чужое предложение", text="Ещё одно")
    mine = other_client.get("/feedback/?mine=1").content.decode()
    assert "Чужое предложение" in mine and "Улучшить отчёты" not in mine
    filtered = client.get("/feedback/?status=new&q=графики").content.decode()
    assert "Улучшить отчёты" in filtered and "Чужое предложение" not in filtered


def test_links_reject_javascript_foreign_host_protocol_relative_and_too_many():
    employee = _employee()
    client = support.logged_in(employee)
    for value in ("javascript:alert(1)", "data:text/html,1", "//evil.example/x",
                  "https://evil.example/tasks/", "http://evil.example/x", "/tasks\\evil"):
        response = _create(client, links=value)
        assert response.status_code == 200
        body = response.content.decode()
        assert 'data-feedback-error="links"' in body, value
        assert model("feedback.FeedbackItem").objects.count() == 0
    too_many = _create(client, links="\n".join(f"/p/{i}" for i in range(11)))
    assert too_many.status_code == 200 and 'data-feedback-error="links"' in too_many.content.decode()
    ok = _create(client, links="http://testserver/tasks/?page=2")
    assert ok.status_code == 302
    item = model("feedback.FeedbackItem").objects.get()
    assert item.links.get().url == "/tasks/?page=2"


def test_author_edits_only_while_new_and_other_user_forbidden():
    author, other = _employee(), _employee()
    client = support.logged_in(author)
    _create(client)
    item = model("feedback.FeedbackItem").objects.get()
    edit = client.get(f"/feedback/{item.pk}/edit/")
    assert edit.status_code == 200 and item.title in edit.content.decode()
    changed = client.post(f"/feedback/{item.pk}/edit/", {
        "kind": "remark", "title": "Новый заголовок", "text": "Новый текст", "links": "/kb/"})
    assert changed.status_code == 302
    item.refresh_from_db()
    assert (item.kind, item.title, item.text) == ("remark", "Новый заголовок", "Новый текст")
    assert list(item.links.values_list("url", flat=True)) == ["/kb/"]
    stranger = support.logged_in(other)
    assert stranger.get(f"/feedback/{item.pk}/edit/").status_code == 403
    assert stranger.post(f"/feedback/{item.pk}/edit/", {"title": "x", "text": "y"}).status_code == 403
    item.status = "accepted"
    item.save(update_fields=["status"])
    assert client.get(f"/feedback/{item.pk}/edit/").status_code == 403
    assert client.post(f"/feedback/{item.pk}/edit/", {"kind": "idea", "title": "x", "text": "y"}).status_code == 403


def test_card_shows_details_links_and_related_poll_empty_state():
    author = _employee()
    client = support.logged_in(author)
    _create(client)
    item = model("feedback.FeedbackItem").objects.get()
    page = client.get(f"/feedback/{item.pk}/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Улучшить отчёты" in html and "Хочу графики и фильтры" in html
    assert 'href="/tasks/"' in html
    assert "Обращение пока не участвует в опросах" in html
    assert f'data-feedback-item="{item.pk}"' in html
    assert client.get("/feedback/999999/").status_code == 404


def test_moderation_routes_require_feedback_manage():
    employee, manager = _employee(), _manager()
    client = support.logged_in(employee)
    _create(client)
    item = model("feedback.FeedbackItem").objects.get()
    assert client.get("/feedback/backlog/").status_code == 403
    assert client.post(f"/feedback/{item.pk}/moderate/", {"status": "accepted"}).status_code == 403
    assert client.post(f"/feedback/{item.pk}/move/", {"direction": "up"}).status_code == 403
    assert client.post(f"/feedback/{item.pk}/moderate/", {"status": "accepted", "release_label": "2027.1"}).status_code == 403
    item.refresh_from_db()
    assert item.status == "new"
    assert support.logged_in(manager).get("/feedback/backlog/").status_code == 200


def test_validation_limits_title_and_text_length():
    client = support.logged_in(_employee())
    assert _create(client, title="x" * 201).status_code == 200
    assert model("feedback.FeedbackItem").objects.count() == 0
    assert _create(client, text="т" * 5001).status_code == 200
    assert model("feedback.FeedbackItem").objects.count() == 0
    assert _create(client, text="т" * 5000).status_code == 302
    assert model("feedback.FeedbackItem").objects.count() == 1


def test_edit_button_on_card_visible_only_to_author_while_new():
    author, other = _employee(), _employee()
    client = support.logged_in(author)
    _create(client)
    item = model("feedback.FeedbackItem").objects.get()
    own_card = client.get(f"/feedback/{item.pk}/").content.decode()
    assert f'href="/feedback/{item.pk}/edit/"' in own_card and "data-feedback-edit" in own_card
    assert f'href="/feedback/{item.pk}/edit/"' in client.get("/feedback/").content.decode()
    stranger_card = support.logged_in(other).get(f"/feedback/{item.pk}/").content.decode()
    assert f'href="/feedback/{item.pk}/edit/"' not in stranger_card
    item.status = "review"
    item.save(update_fields=["status"])
    own_card = client.get(f"/feedback/{item.pk}/").content.decode()
    assert f'href="/feedback/{item.pk}/edit/"' not in own_card
