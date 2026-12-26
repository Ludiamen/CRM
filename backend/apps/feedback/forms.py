"""Данные форм обращений: значения полей, ссылки и список файлов (SPEC-045)."""
from apps.feedback.services import links

KINDS = (("remark", "Замечание"), ("idea", "Предложение"))
SORTS = (("support", "По поддержке"), ("new", "По дате"), ("rank", "По порядку backlog"))


def blank_values() -> dict:
    return {"kind": "remark", "title": "", "text": "", "links": ""}


def values_from_post(post) -> dict:
    return {
        "kind": post.get("kind", "remark"),
        "title": post.get("title", ""),
        "text": post.get("text", ""),
        "links": post.get("links", ""),
    }


def values_from_item(item) -> dict:
    return {
        "kind": item.kind,
        "title": item.title,
        "text": item.text,
        "links": "\n".join(item.links.values_list("url", flat=True)),
    }


def initial_page_link(value: str, host: str) -> str:
    """Безопасная подстановка текущей страницы портала в основную ссылку."""
    try:
        return links.normalize_page(value or "", host=host)
    except Exception:  # noqa: BLE001 — негодный параметр просто не подставляется
        return ""
