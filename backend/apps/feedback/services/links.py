"""Проверка ссылок обращения на внутренние страницы портала."""
from urllib.parse import urlsplit

from apps.feedback.services.errors import FeedbackError

MAX_LINKS = 10


def normalize_links(values, host: str = "") -> list[str]:
    result = []
    for value in values or []:
        text = str(value or "").strip()
        if not text:
            continue
        if any(ord(ch) < 32 for ch in text) or "\\" in text or text.startswith("//"):
            raise FeedbackError("invalid_link", "links", "Ссылка должна вести на страницу портала.")
        if text.startswith("/"):
            url = text
        else:
            parsed = urlsplit(text)
            if parsed.scheme not in ("http", "https") or not parsed.netloc or not host:
                raise FeedbackError("invalid_link", "links", "Ссылка должна вести на страницу портала.")
            if parsed.netloc.lower() != host.lower():
                raise FeedbackError("invalid_link", "links", "Ссылка должна вести на страницу портала.")
            url = parsed.path or "/"
            if parsed.query:
                url += "?" + parsed.query
        if len(url) > 500:
            raise FeedbackError("invalid_link", "links", "Ссылка должна вести на страницу портала.")
        if url not in result:
            result.append(url)
    if len(result) > MAX_LINKS:
        raise FeedbackError("too_many_links", "links", "Не больше 10 ссылок.")
    return result


def normalize_page(value: str, host: str = "") -> str:
    """Основная страница: пусто или проверенный внутренний путь."""
    value = (value or "").strip()
    if not value:
        return ""
    return normalize_links([value], host=host)[0]
