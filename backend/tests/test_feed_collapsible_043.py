"""Срез 043: сворачиваемые блоки ленты и компактные записи.

По умолчанию на главной раскрыт только блок «Записи»; форма публикации, фильтры и «Важное» свёрнуты.
В записи сразу видны автор, текст и действия, а получатели, вложения и комментарии — под спойлерами.
"""
from html.parser import HTMLParser

import pytest

from tests import support
from tests import support_feed as feed

pytestmark = pytest.mark.django_db

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = {name: (value or "") for name, value in attrs}
        self.parent = parent
        self.children = []

    def walk(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.walk()

    def find(self, tag=None, cls=None, **attrs):
        wanted = {name.replace("_", "-"): value for name, value in attrs.items()}
        out = []
        for node in self.walk():
            if tag is not None and node.tag != tag:
                continue
            if cls is not None and cls not in node.attrs.get("class", "").split():
                continue
            if all(name in node.attrs and (value is True or node.attrs[name] == value)
                   for name, value in wanted.items()):
                out.append(node)
        return out

    def first(self, tag=None, cls=None, **attrs):
        found = self.find(tag, cls=cls, **attrs)
        return found[0] if found else None

    def inside_closed_details(self):
        node = self.parent
        while node is not None:
            if node.tag == "details" and "open" not in node.attrs:
                return True
            node = node.parent
        return False


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", [], None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.cur = node.parent


def _doc(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200, f"{path}: {response.status_code}"
    parser = _Tree()
    parser.feed(response.content.decode("utf-8"))
    return parser.root


def _post_fixture():
    author = feed.as_writer()
    reader_user = support.make_with_permissions("tasks.use", full_name="Читатель Задач")
    reader = feed.Session(reader_user, support.logged_in(reader_user))
    post = feed.make_post(author.user, "post", to=("all",), text="Текст компактной записи")
    feed.make_important(author.user, to=("all",), text="Важная запись для блока")
    feed.comment(post, author.user, "Комментарий под спойлером")
    return author, reader, post


def test_feed_blocks_are_collapsible_and_only_posts_open_by_default():
    _author, reader, _post = _post_fixture()
    doc = _doc(reader.client)

    blocks = {node.attrs.get("id"): node for node in doc.find("details", cls="feed-block")}
    assert {"feed-composer", "feed-filters-block", "feed-important-block", "feed-list-block"} <= set(blocks)
    assert "open" in blocks["feed-list-block"].attrs
    for block_id in ("feed-composer", "feed-filters-block", "feed-important-block"):
        assert "open" not in blocks[block_id].attrs, f"блок {block_id} должен быть свёрнут"
    assert blocks["feed-list-block"].first("summary", cls="feed-block-summary") is not None
    assert blocks["feed-composer"].first("summary", cls="feed-block-summary") is not None
    assert blocks["feed-filters-block"].first("summary", cls="feed-block-summary") is not None
    assert blocks["feed-important-block"].first("summary", cls="feed-block-summary") is not None


def test_post_details_and_comments_are_collapsed_while_author_text_and_actions_stay_visible():
    _author, reader, post = _post_fixture()
    doc = _doc(reader.client)
    article = doc.first("article", id=f"feed-post-{post.pk}")
    assert article is not None

    # Автор, текст и действия — вне свёрнутых details.
    for node in (
        article.first(data_feed_author=True),
        article.first(id=f"feed-post-{post.pk}-body"),
        article.first(data_feed_like=True),
        article.first(data_action="create-task"),
    ):
        assert node is not None
        assert not node.inside_closed_details(), f"элемент {node.tag} должен быть виден сразу"

    # Получатели, вложения и комментарии — под спойлерами.
    for part in ("to", "files", "comments"):
        node = article.first(id=f"feed-post-{post.pk}-{part}")
        assert node is not None
        assert node.inside_closed_details(), f"часть {part} должна быть под спойлером"
    assert article.first("form", data_feed_comment_form=True).inside_closed_details()
    assert article.first(id=f"feed-post-{post.pk}-ccount") is not None

    # Спойлеры подписаны.
    summaries = [node.attrs.get("class", "") for node in article.find("summary")]
    assert any("feed-spoiler-summary" in cls for cls in summaries)
    assert any("feed-comments-summary" in cls for cls in summaries)
    assert article.first("details", cls="feed-comments-spoiler") is not None


def test_post_card_page_keeps_comments_collapsed_too():
    _author, reader, post = _post_fixture()
    doc = _doc(reader.client, f"/feed/{post.pk}/")
    article = doc.first("article", id=f"feed-post-{post.pk}")
    comments = article.first(id=f"feed-post-{post.pk}-comments")
    assert comments is not None and comments.inside_closed_details()
