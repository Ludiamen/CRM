"""Опросы по выбранным обращениям (SPEC-045 FR-1308)."""
from apps.feedback.models import FeedbackItem
from apps.feedback.services.errors import FeedbackError
from apps.polls.services import create as poll_create

MIN_ITEMS = 2
MAX_ITEMS = 10
DEFAULT_QUESTION = "Какие предложения развивать?"


def parse_ids(values) -> list[int]:
    if values is None:
        return []
    if isinstance(values, (str, bytes)):
        values = [values]
    ids = []
    for value in values:
        text = str(value).strip()
        if text.isdigit():
            ids.append(int(text))
    return list(dict.fromkeys(ids))


def selected_items(values) -> list[FeedbackItem]:
    ids = parse_ids(values)
    if not MIN_ITEMS <= len(ids) <= MAX_ITEMS:
        raise FeedbackError("selection_count", "ids",
                            f"Выберите от {MIN_ITEMS} до {MAX_ITEMS} обращений.")
    rows = {row.pk: row for row in FeedbackItem.objects.filter(pk__in=ids).select_related("author")}
    if len(rows) != len(ids):
        raise FeedbackError("selection_missing", "ids", "Некоторые выбранные обращения не найдены.")
    return [rows[pk] for pk in ids]


def create_from_items(author, *, values, title, anonymity, ends_at, question_text, option_texts=()):
    items = selected_items(values)
    texts = list(option_texts or [])
    options = []
    for index, item in enumerate(items):
        text = texts[index].strip() if index < len(texts) and str(texts[index]).strip() else item.title
        options.append({"text": text, "feedback_item_id": item.pk})
    question = {"text": (question_text or "").strip() or DEFAULT_QUESTION, "multiple": False,
                "options": options}
    return poll_create.create_poll(author, title=title, anonymity=anonymity, ends_at=ends_at,
                                   questions=[question])
