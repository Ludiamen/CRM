"""Маркеры упоминаний `@[u<id>]`, `@[c<id>]` и `@[b<id>]`, подсказка «@» (срез 008, T-8209/T-8210; CONTRACT-008, 5.2; срез 032, T-32008).

`extract(text)` — три набора номеров по маркерам; повтор не добавляет элемент, маркер вне формы
`@[u|c|b][1-9]\\d{0,8}` упоминанием не считается. `suggest(user, chat, q)` — до 20 строк: действующие участники
чата (ФИО и подразделение), активные боты чата (строкой «бот», SPEC-032, FR-1172) и свои чаты (название); пустой
или односимвольный запрос и личный диалог — пусто. Предел `over_limit` — 20 разных людей и ботов вместе
(чаты, как и раньше, не входят).
"""
import re

from django.apps import apps
from django.db.models import CharField, Value
from django.db.models.functions import Lower, Replace

from apps.core.models import User, UserKind, UserState
from apps.messenger.models import Chat
from apps.messenger.services import members

PERSON = re.compile(r"@\[u([1-9]\d{0,8})\]")
CHAT = re.compile(r"@\[c([1-9]\d{0,8})\]")
BOT = re.compile(r"@\[b([1-9]\d{0,8})\]")
MENTION_LIMIT = 20
SUGGEST_LIMIT = 20
MIN_QUERY = 2
HIDDEN_STATES = ("dismissed", "invited")


def extract(text: str) -> tuple[frozenset[int], frozenset[int], frozenset[int]]:
    """Наборы номеров людей, чатов и ботов из маркеров текста (без обращения к базе)."""
    source = text or ""
    people = frozenset(int(match.group(1)) for match in PERSON.finditer(source))
    chats = frozenset(int(match.group(1)) for match in CHAT.finditer(source))
    bots = frozenset(int(match.group(1)) for match in BOT.finditer(source))
    return people, chats, bots


def over_limit(*groups) -> bool:
    """Предел — 20 разных людей и ботов на сообщение; повторы предела не расходуют (FR-655; SPEC-032, FR-1172).

    Чаты, как и раньше, в предел не входят: группа передаётся аргументом, а не читается из текста.
    """
    return sum(len(group) for group in groups) > MENTION_LIMIT


def suggest(user, chat, q: str) -> list[dict]:
    """Подсказка «@»: участники текущего чата, его активные боты и свои чаты, до 20 строк (FR-655; FR-1172).

    В личном диалоге подсказка пуста (и бот-собеседник не предлагается); запрос короче двух знаков —
    пусто. Уволенные в участники не входят (`members.members` уже без них). Строки — словари
    `{"value": "u<id>"|"c<id>"|"b<id>", "label": ..., "unit": ...}`; строка бота несёт пометку «бот»
    в `unit` (SPEC-032).
    """
    query = (q or "").strip()
    if chat.kind == Chat.Kind.PERSONAL or len(query) < MIN_QUERY:
        return []

    fold = query.lower().replace("ё", "е")
    rows: list[dict] = []
    rows.extend(_people_rows(chat, fold))
    rows.extend(_bot_rows(chat, fold))
    if len(rows) < SUGGEST_LIMIT:
        rows.extend(_chat_rows(user, chat, fold, SUGGEST_LIMIT - len(rows)))
    return rows[:SUGGEST_LIMIT]


def _folded(expression):
    return Replace(Lower(expression), Value("ё"), Value("е"), output_field=CharField())


def _people_rows(chat, fold: str) -> list[dict]:
    ids = members.members(chat)
    if not ids:
        return []
    found = (User.objects.filter(pk__in=ids, kind=UserKind.EMPLOYEE)
             .exclude(state__in=HIDDEN_STATES)
             .annotate(_folded_name=_folded("full_name"))
             .filter(_folded_name__contains=fold)
             .order_by("_folded_name", "pk")[:SUGGEST_LIMIT])
    structure = None
    if apps.is_installed("apps.org"):
        from apps.org.services import structure as org_structure

        structure = org_structure
    rows = []
    for person in found:
        units = structure.units_of(person) if structure is not None else []
        rows.append({"value": f"u{person.pk}", "label": person.full_name,
                     "unit": ", ".join(unit.name for unit in units)})
    return rows


def _bot_rows(chat, fold: str) -> list[dict]:
    """Активные боты чата строкой «бот» (SPEC-032, FR-1172); выключенные и удалённые не предлагаются."""
    from apps.messenger.models import Bot

    rows = []
    bots = (Bot.objects.filter(chats__chat=chat, deleted_at__isnull=True, state=Bot.State.ACTIVE)
            .order_by("name", "pk"))
    for bot in bots:
        if fold in bot.name.lower().replace("ё", "е"):
            rows.append({"value": f"b{bot.pk}", "label": bot.name, "unit": "бот"})
    return rows


def _chat_rows(user, current, fold: str, limit: int) -> list[dict]:
    rows = []
    for chat in members.visible_chats(user).order_by("id")[:100]:
        title = _title(chat)
        if title and fold in title.lower().replace("ё", "е"):
            rows.append({"value": f"c{chat.pk}", "label": title, "unit": ""})
            if len(rows) >= limit:
                break
    return rows


def _title(chat) -> str:
    from apps.messenger.services import page

    return page.chat_title(chat, None)