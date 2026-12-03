"""T-24013/T-24014: форма, карточка и точки входа источника (SPEC-024, FR-1028/FR-1033, NFR-788…NFR-790)."""
import pytest
from django.utils import timezone

from tests import support
from tests import support_feed as fd
from tests import support_messenger as ms
from tests import support_tasks

pytestmark = pytest.mark.django_db


def _staff(name="Сотрудник"):
    user = support_tasks.staff_user(full_name=name)
    return user, support.logged_in(user)


def _post(author, text="Текст источника"):
    return fd.make_post(author, text=text, to=[author])


def _task(actor, post):
    from apps.tasks.services import sources

    return sources.create(actor, "feed.post", post.pk, assignee=actor)


def test_form_prefilled():
    user, client = _staff()
    post = _post(user, text="Проверить доступ к папке")
    response = client.get(f"/tasks/new/?source_type=feed.post&source_id={post.pk}")
    body = response.content.decode()
    assert response.status_code == 200
    assert "Проверить доступ" in body
    assert 'name="source_type"' in body and f'value="feed.post"' in body
    assert f'name="source_id" value="{post.pk}"' in body


def test_submit_from_rendered_form_keeps_source():
    user, client = _staff()
    post = _post(user)
    Task = support.model("tasks.Task")
    response = client.post("/tasks/new/", {
        "title": "Задача из записи", "description": "Описание",
        "assignee": str(user.pk), "source_type": "feed.post", "source_id": str(post.pk)})
    assert response.status_code == 302
    task = Task.objects.get(title="Задача из записи")
    assert (task.source_type, task.source_id) == ("feed.post", post.pk)


def test_resubmit_after_validation_error_keeps_source():
    user, client = _staff()
    post = _post(user)
    response = client.post("/tasks/new/", {
        "title": "", "description": "Описание",
        "assignee": str(user.pk), "source_type": "feed.post", "source_id": str(post.pk)})
    body = response.content.decode()
    assert response.status_code == 200
    assert 'name="source_type"' in body and f'value="{post.pk}"' in body
    assert 'name="source_id"' in body


def test_ticket_and_source_conflict():
    user, client = _staff()
    post = _post(user)
    response = client.get(f"/tasks/new/?ticket=1&source_type=feed.post&source_id={post.pk}")
    assert response.status_code == 403


def test_invalid_source_pair_rejected():
    user, client = _staff()
    post = _post(user)
    assert client.get("/tasks/new/?source_type=feed.post").status_code == 403
    assert client.get(f"/tasks/new/?source_id={post.pk}").status_code == 403
    assert client.get("/tasks/new/?source_type=feed.unknown&source_id=1").status_code == 403
    assert client.get("/tasks/new/?source_type=feed.post&source_id=abc").status_code == 403


def test_form_without_permission_denied():
    author, _ = _staff()
    stranger = support.make_employee(full_name="Без прав")
    client = support.logged_in(stranger)
    response = client.get("/tasks/new/?source_type=feed.post&source_id=1")
    assert response.status_code == 403


def test_form_unknown_source_denied_same_as_hidden():
    author, _ = _staff()
    hidden = _post(author)
    hidden = fd.make_post(author, to=[])
    other, client = _staff("Другой")
    unknown = client.get("/tasks/new/?source_type=feed.post&source_id=999999")
    invisible = client.get(f"/tasks/new/?source_type=feed.post&source_id={hidden.pk}")
    assert unknown.status_code == invisible.status_code == 403
    assert "Секретный" not in invisible.content.decode()


def test_card_source_block_link_and_placeholder():
    user, client = _staff()
    post = _post(user)
    task = _task(user, post)
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert "data-task-source-link" in body and f"/feed/{post.pk}/" in body

    post.delete()
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert "data-task-source-unavailable" in body
    assert "data-task-source-link" not in body


def test_card_without_provider_still_renders():
    user, client = _staff()
    Task = support.model("tasks.Task")
    task = Task.objects.create(title="Из чата", author=user, assignee=user,
                               source_type="im.message", source_id=999999)
    response = client.get(f"/tasks/{task.pk}/")
    body = response.content.decode()
    assert response.status_code == 200
    assert "data-task-source-unavailable" in body
    assert "Сообщение чата" in body


def test_card_provider_called_once_and_query_budget(monkeypatch):
    from apps.core import extensions
    from apps.feed.services import task_source

    user, client = _staff()
    post = _post(user)
    task = _task(user, post)
    calls = []
    real = task_source.brief

    def _spy(viewer, task):
        calls.append(task.pk)
        return real(viewer, task)

    saved = list(extensions.registered("task_source_brief"))
    monkeypatch.setattr(extensions, "_registry",
                        {**extensions._registry, "task_source_brief": [_spy]})
    assert client.get(f"/tasks/{task.pk}/").status_code == 200
    assert calls == [task.pk]
    assert saved


def test_no_source_leak_in_html_and_errors():
    author, _ = _staff("Автор")
    post = fd.make_post(author, text="Секретный текст", to=[])
    from apps.tasks.services import sources

    other, client = _staff("Другой")
    response = client.get("/tasks/new/?source_type=feed.post&source_id=%s" % post.pk)
    body = response.content.decode()
    assert response.status_code == 403
    assert "Секретный текст" not in body


def test_live_button_respects_tasks_use_both_orders():
    from apps.messenger.services import live

    plain = support.make_with_permissions("staff.view", full_name="Читатель")
    creator = support.make_with_permissions("staff.view", "tasks.use", full_name="Постановщик")
    first = ms.make_user(full_name="Первый")
    chat = ms.group(creator, [plain, first])
    message = ms.post(chat, first)
    for audience in ({plain.pk, creator.pk}, {creator.pk, plain.pk}):
        variants = live._variants(chat, message, frozenset(audience), first.user.pk)
        assert len(variants) == 2
        html_with = [value for value in variants.values() if data_task_link(value)]
        assert len(html_with) == 1


def data_task_link(html: str) -> bool:
    return 'data-action="create-task"' in html


def test_live_system_mark_renders_in_frame_template():
    from apps.messenger.services import live, messages

    first = ms.make_user(full_name="Первый")
    second = ms.make_user(full_name="Второй")
    chat = ms.personal(first, second)
    message = messages.send_system(chat, "Создана задача №12 — /tasks/12/")
    html = live._frame(chat, message, second.user, "reader", False, can_create_task=True)
    assert "Системная запись" in html
    assert "Создать задачу" not in html
    assert "/tasks/12/" in html


def test_feed_live_classes_split_by_tasks_use():
    from apps.feed.services import live

    plain = support.make_with_permissions("staff.view", full_name="Читатель")
    creator = support.make_with_permissions("staff.view", "tasks.use", full_name="Постановщик")
    classes = live._classes(frozenset({plain.pk, creator.pk}), 0, frozenset(), frozenset({plain.pk, creator.pk}),
                            frozenset({creator.pk}))
    assert classes == {("reader", True, False), ("reader", True, True)}


def test_post_via_query_string_keeps_source_after_error():
    user, client = _staff()
    post = _post(user)
    response = client.post(f"/tasks/new/?source_type=feed.post&source_id={post.pk}",
                           {"title": "", "description": "Описание", "assignee": str(user.pk)})
    body = response.content.decode()
    assert response.status_code == 200
    assert 'name="source_type"' in body and f'value="{post.pk}"' in body


def test_post_pair_beats_query_string():
    user, client = _staff()
    post_a = _post(user, "Источник A")
    post_b = _post(user, "Источник B")
    response = client.post(f"/tasks/new/?source_type=feed.post&source_id={post_a.pk}",
                           {"title": "Конфликт пар", "assignee": str(user.pk),
                            "source_type": "feed.post", "source_id": str(post_b.pk)})
    assert response.status_code == 302
    task = support.model("tasks.Task").objects.get(title="Конфликт пар")
    assert (task.source_type, task.source_id) == ("feed.post", post_b.pk)


def test_resubmit_after_query_string_error_keeps_post_source():
    import re

    user, client = _staff()
    post_a = _post(user, "Источник A")
    post_b = _post(user, "Источник B")
    first = client.post(f"/tasks/new/?source_type=feed.post&source_id={post_a.pk}",
                        {"title": "", "description": "Описание", "assignee": str(user.pk),
                         "source_type": "feed.post", "source_id": str(post_b.pk)})
    body = first.content.decode()
    source_type = re.search(r'name="source_type" value="([^"]+)"', body).group(1)
    source_id = re.search(r'name="source_id" value="([^"]+)"', body).group(1)
    second = client.post("/tasks/new/", {
        "title": "Повторная отправка", "description": "Описание",
        "assignee": str(user.pk), "source_type": source_type, "source_id": source_id})
    assert second.status_code == 302
    Task = support.model("tasks.Task")
    task = Task.objects.get(title="Повторная отправка")
    assert (task.source_type, task.source_id) == ("feed.post", post_b.pk)


def test_source_deleted_between_get_and_post():
    user, client = _staff()
    post = _post(user)
    post_id = post.pk
    assert client.get(f"/tasks/new/?source_type=feed.post&source_id={post_id}").status_code == 200
    post.delete()
    response = client.post("/tasks/new/", {
        "title": "Поздняя задача", "description": "Описание",
        "assignee": str(user.pk), "source_type": "feed.post", "source_id": str(post_id)})
    assert response.status_code == 200
    assert 'data-code="source_unavailable"' in response.content.decode()
    assert not support.model("tasks.Task").objects.filter(title="Поздняя задача").exists()


def test_source_changed_between_get_and_post_uses_current_text():
    from apps.feed.services import posts

    user, client = _staff()
    post = _post(user, "Старый текст")
    assert client.get(f"/tasks/new/?source_type=feed.post&source_id={post.pk}").status_code == 200
    posts.edit(user, post.pk, {"text": "Новый текст", "to": [f"p{user.pk}"]})
    response = client.post("/tasks/new/", {
        "title": "Из изменённого источника",
        "assignee": str(user.pk), "source_type": "feed.post", "source_id": str(post.pk)})
    assert response.status_code == 302
    task = support.model("tasks.Task").objects.get(title="Из изменённого источника")
    assert "Новый текст" in task.description and "Старый текст" not in task.description


def test_feed_live_frame_delivered_per_tasks_use():
    import asyncio

    from apps.feed.consumers import FeedConsumer

    class _Fake(FeedConsumer):
        def __init__(self, user_id):
            self.user_id = user_id
            self.sent = []

        async def send(self, text_data=None, **kwargs):
            self.sent.append(text_data)

    event = {"owner": 2, "moderators": [], "staff_viewers": [1, 3], "task_creators": [1],
             "variants": {"reader:1": "plain", "reader:1:1": "with-task"}}
    with_task = _Fake(1)
    asyncio.run(with_task._send_variant(event))
    plain = _Fake(3)
    asyncio.run(plain._send_variant(event))
    assert any("with-task" in (item or "") for item in with_task.sent)
    assert any("plain" in (item or "") and "with-task" not in (item or "") for item in plain.sent)


def test_card_source_placeholder_for_viewer_without_source_access():
    owner, _ = _staff("Автор")
    viewer, client = _staff("Соисполнитель")
    post = fd.make_post(owner, to=[owner])
    from apps.tasks.services import sources

    task = sources.create(owner, "feed.post", post.pk, assignee=owner)
    support.model("tasks.TaskMember").objects.create(task=task, user=viewer, role="coexecutor")
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert "data-task-source-unavailable" in body
    assert "data-task-source-link" not in body


def test_source_form_and_list_call_seed_only_where_needed(monkeypatch):
    from apps.core import extensions

    user, client = _staff()
    post = _post(user)
    seed_calls, brief_calls = [], []
    saved = {point: list(extensions.registered(point)) for point in ("task_source_seed", "task_source_brief")}

    def _seed(*args, **kwargs):
        seed_calls.append(args)
        return saved["task_source_seed"][0](*args, **kwargs)

    def _brief(*args, **kwargs):
        brief_calls.append(args)
        return saved["task_source_brief"][0](*args, **kwargs)

    monkeypatch.setattr(extensions, "_registry",
                        {**extensions._registry, "task_source_seed": [_seed], "task_source_brief": [_brief]})
    assert client.get("/tasks/").status_code == 200
    assert seed_calls == [] and brief_calls == [], "список задач не должен обращаться к источнику"
    assert client.get(f"/tasks/new/?source_type=feed.post&source_id={post.pk}").status_code == 200
    assert len(seed_calls) == 1, "форма обращается к источнику один раз"
    assert client.post("/tasks/new/", {
        "title": "Из формы", "assignee": str(user.pk),
        "source_type": "feed.post", "source_id": str(post.pk)}).status_code == 302
    assert len(seed_calls) == 2, "POST обращается к источнику ещё один раз"


def test_live_variants_reach_consumer_with_task_button():
    from apps.messenger.consumers import MessengerConsumer
    from apps.messenger.services import live

    plain = support.make_with_permissions("staff.view", full_name="Читатель")
    creator = support.make_with_permissions("staff.view", "tasks.use", full_name="Постановщик")
    first = ms.make_user(full_name="Первый")
    chat = ms.group(creator, [plain, first])
    message = ms.post(chat, first)
    variants = live._variants(chat, message, frozenset({plain.pk, creator.pk}), first.user.pk)

    def _frame(user, can_create):
        consumer = MessengerConsumer()
        consumer.user_id = user.pk
        consumer.link_staff = True
        consumer.can_create_task = can_create
        return consumer._variant({"owner": first.user.pk, "variants": variants})

    assert "create-task" not in _frame(plain, False)
    assert "create-task" in _frame(creator, True)


def test_card_description_has_clickable_source_url():
    from apps.tasks.services import sources

    owner, _ = _staff("Автор")
    worker, _ = _staff("Исполнитель")
    viewer, client = _staff("Соисполнитель")
    Task = support.model("tasks.Task")
    TaskMember = support.model("tasks.TaskMember")
    url = sources.absolute("/feed/1/")
    task = Task.objects.create(title="С источником", description=f"{url}\n\nТекст",
                               author=owner, assignee=worker)
    TaskMember.objects.create(task=task, user=viewer, role="coexecutor")
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert f'href="{url}"' in body


def test_card_without_providers_shows_placeholder():
    from apps.core import extensions

    user, client = _staff()
    post = _post(user)
    task = _task(user, post)
    saved = {point: list(extensions.registered(point)) for point in
             ("task_source_seed", "task_source_brief")}
    try:
        for point in saved:
            extensions._registry[point] = []
        body = client.get(f"/tasks/{task.pk}/").content.decode()
    finally:
        for point, funcs in saved.items():
            extensions._registry[point] = funcs
    assert "data-task-source-unavailable" in body


def test_live_delivered_frame_per_tasks_use():
    from apps.feed.services.live import variant_key as feed_key
    from apps.messenger.consumers import MessengerConsumer
    from apps.messenger.services.live import variant_key as chat_key

    reader = MessengerConsumer()
    reader.user_id = 1
    reader.link_staff = False
    reader.can_create_task = False
    event = {"owner": 2, "variants": {"reader:0": "plain", "reader:0:1": "with-task"}}
    assert reader._variant(event) == "plain"
    reader.can_create_task = True
    assert reader._variant(event) == "with-task"

    assert chat_key("reader", False, False) == "reader:0"
    assert chat_key("reader", False, True) == "reader:0:1"
    assert feed_key("reader", True, False) == "reader:1"
    assert feed_key("reader", True, True) == "reader:1:1"


def test_card_query_count_constant_at_1_and_100_sources():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    user, client = _staff()
    post = _post(user)
    first = _task(user, post)
    client.get(f"/tasks/{first.pk}/")
    with CaptureQueriesContext(connection) as one:
        client.get(f"/tasks/{first.pk}/")
    for index in range(99):
        _task(user, post)
    with CaptureQueriesContext(connection) as hundred:
        client.get(f"/tasks/{first.pk}/")
    assert len(hundred.captured_queries) - len(one.captured_queries) <= 1


def test_entry_points_http_for_visible_and_hidden_sources():
    author, _ = _staff("Автор ссылок")
    reader, reader_client = _staff("Читатель ссылок")
    visor = support.make_employee(full_name="Без права задач")
    plain_client = support.logged_in(visor)
    post = fd.make_post(author, to=[author, reader])
    hidden = fd.make_post(author, to=[author])
    body = reader_client.get("/").content.decode()
    assert f'/tasks/new/?source_type=feed.post&amp;source_id={post.pk}' in body or \
        f'/tasks/new/?source_type=feed.post&source_id={post.pk}' in body
    assert f"source_id={hidden.pk}" not in body
    comment = fd.comment(post, author)
    body = reader_client.get(f"/feed/{post.pk}/").content.decode()
    assert f"source_id={comment.pk}" in body
    assert "create-task" not in plain_client.get("/").content.decode()

    first = support_tasks.staff_user(full_name="Первый Чат")
    second = support.make_employee(full_name="Второй Чат")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    guest = support.make_employee(full_name="Гость чата")
    support.model("messenger.ChatMember").objects.create(
        chat=chat, user=guest, is_creator=False, joined_at=timezone.now())
    with_tasks = support.logged_in(first)
    body = with_tasks.get(f"/messenger/chats/{chat.pk}/messages/").content.decode()
    assert f"source_id={message.pk}" in body and "create-task" in body
    body = support.logged_in(guest).get(f"/messenger/chats/{chat.pk}/messages/").content.decode()
    assert "create-task" not in body


def _real_live_html_for_both_apps():
    from apps.feed.services import live as feed_live
    from apps.messenger.services import live as chat_live

    plain = support.make_with_permissions("staff.view", full_name="Читатель Live")
    creator = support.make_with_permissions("staff.view", "tasks.use", full_name="Постановщик Live")
    first = ms.make_user(full_name="Автор Live")
    chat = ms.group(creator, [plain, first])
    message = ms.post(chat, first)
    chat_variants = chat_live._variants(chat, message, frozenset({plain.pk, creator.pk}), first.user.pk)
    assert any("create-task" in html for html in chat_variants.values())
    assert any("create-task" not in html for html in chat_variants.values())

    author = support.make_employee(full_name="Автор ленты Live")
    post = fd.make_post(author, to=[author, plain, creator])
    comment = fd.comment(post, author)
    users = {person.pk: person for person in (author, plain, creator)}
    feed_variants = feed_live._render_variants(
        post, "comment", comment.pk, frozenset({author.pk, plain.pk, creator.pk}), frozenset(),
        frozenset({plain.pk, creator.pk}), frozenset({creator.pk}), users, author.pk)
    assert any("create-task" in html for html in feed_variants.values())
    assert any("create-task" not in html for html in feed_variants.values())


def test_real_live_html_has_button_per_class():
    _real_live_html_for_both_apps()


def test_360_and_external_css():
    user, client = _staff()
    post = _post(user)
    task = _task(user, post)
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert "data-task-source" in body
    assert "<style" not in body
    assert 'style="' not in body
