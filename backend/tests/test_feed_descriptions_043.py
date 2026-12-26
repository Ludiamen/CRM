"""Срез 043: описания полей и разделов ленты.

Проверяет, что у формы публикации, фильтров, комментариев и форм правки есть видимые подсказки,
а поля связаны с ними через `aria-describedby`.
"""
from html.parser import HTMLParser

import pytest

from tests import support_feed as feed

pytestmark = pytest.mark.django_db


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.described = set()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        data = {name: value or "" for name, value in attrs}
        if data.get("id"):
            self.ids.add(data["id"])
        if data.get("aria-describedby"):
            self.described.update(data["aria-describedby"].split())

    def handle_data(self, data):
        self.parts.append(data)

    @property
    def text(self):
        return " ".join("".join(self.parts).split())


def _page(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200, f"{path}: {response.status_code}"
    parser = _Text()
    parser.feed(response.content.decode("utf-8"))
    return parser


def test_feed_page_has_visible_section_and_field_descriptions():
    author = feed.as_writer()
    reader = feed.as_plain()
    post = feed.make_post(author.user, "post", to=("all",), text="Запись с подсказками")
    feed.make_important(author.user, to=("all",), text="Важное с подсказками")
    feed.comment(post, author.user, "Комментарий с подсказкой")

    parser = _page(reader.client)
    for phrase in (
        "Новости, объявления и события коллег в одном месте",
        "Поиск по ленте",
        "Фильтры применяются к основной ленте",
        "Вид записей",
        "С даты",
        "По дату",
        "Новая запись",
        "«Сообщение» — обычная запись",
        "Чтобы упомянуть коллегу, введите @",
        "Кто увидит запись и получит уведомление",
        "До какого момента запись будет закреплена",
        "До 10 файлов, каждый не больше 20 МБ",
        "Ответ увидят все, у кого есть доступ к записи",
        "Важное",
        "Закреплённые объявления с неистёкшим сроком",
        "Записи",
    ):
        assert phrase in parser.text, f"на странице ленты нет подсказки: {phrase}"

    for hint_id, field_id in (
        ("feed-text-hint", "id_feed_text"),
        ("feed-to-hint", "id_feed_to"),
        ("feed-files-hint", "id_feed_upload"),
    ):
        assert hint_id in parser.ids
        assert field_id in parser.ids
    assert {"feed-text-hint", "feed-to-hint", "feed-files-hint"} <= parser.described
    assert f"feed-comment-hint-{post.pk}" in parser.ids
    assert f"feed-comment-hint-{post.pk}" in parser.described


def test_feed_edit_forms_explain_recipient_and_file_rules():
    author = feed.as_writer()
    post = feed.make_post(author.user, "post", to=("all",), text="Запись для правки")
    comment = feed.comment(post, author.user, "Комментарий для правки")

    edit = _page(author.client, f"/feed/{post.pk}/edit/")
    for phrase in (
        "Правка записи",
        "уже выбранных адресатов убрать нельзя",
        "Отметьте файлы, которые нужно убрать",
        "до 10 файлов по 20 МБ",
    ):
        assert phrase in edit.text, f"в форме правки записи нет подсказки: {phrase}"

    comment_edit = _page(author.client, f"/feed/comments/{comment.pk}/edit/")
    for phrase in (
        "Измените текст комментария",
        "Отметьте файлы, которые нужно убрать",
        "до 3 файлов по 20 МБ",
    ):
        assert phrase in comment_edit.text, f"в форме правки комментария нет подсказки: {phrase}"
