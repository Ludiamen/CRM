"""Команды ботов: имя, регистрация, снятие и маршрут (срез 032, T-32015; SPEC-032, FR-1173, FR-1178).

PLAN-032 «Службы мессенджера» → `services/bot_commands.py`. Имя — `[a-z0-9_]{1,32}` без слэша:
слэш добавляет пользователь в тексте сообщения. Регистрация через API идемпотентна — повторная
не создаёт второй строки (FR-1178); снятие прекращает маршрут. `command_name` выделяет имя из
первого токена текста; сообщение `/имя` уходит только активным ботам чата, зарегистрировавшим
имя, — без регистрации команда никому не уходит (FR-1173). Меню и автодополнение команд в срез
не входят: регистрация нужна только для маршрута.
"""
import re

from django.utils import timezone

from apps.messenger.models import BotCommand
from apps.messenger.services.errors import MessengerError

NAME_PATTERN = re.compile(r"[a-z0-9_]{1,32}")


def command_name(text: str) -> str:
    """Имя команды из первого токена сообщения: `/имя …` → `имя` в нижнем регистре; не команда — пусто.

    Слэш и аргументы не входят в имя; первый токен без слэша или из одного слэша командой не считается.
    """
    tokens = (text or "").split()
    if not tokens:
        return ""
    first = tokens[0]
    if not first.startswith("/") or len(first) < 2:
        return ""
    return first[1:].lower()


def validate_name(raw) -> str:
    """Проверить имя команды: строго `[a-z0-9_]{1,32}` в нижнем регистре (FR-1178); иначе отказ
    `bot_command_name` у поля `name`."""
    name = raw if isinstance(raw, str) else ""
    if not NAME_PATTERN.fullmatch(name):
        raise MessengerError("bot_command_name", field="name")
    return name


def register(bot, name) -> str:
    """Зарегистрировать команду у бота (FR-1178): идемпотентно — повторная регистрация того же
    имени не создаёт второй строки. Возвращает имя."""
    clean = validate_name(name)
    BotCommand.objects.get_or_create(bot=bot, name=clean, defaults={"created_at": timezone.now()})
    return clean


def unregister(bot, name) -> bool:
    """Снять регистрацию команды у бота (FR-1178): маршрут `/имя` прекращается. Возвращает, была ли строка."""
    clean = validate_name(name)
    removed, _ = BotCommand.objects.filter(bot=bot, name=clean).delete()
    return bool(removed)


def registered_bot_ids(bots, name: str) -> set[int]:
    """Номера ботов из `bots`, зарегистрировавших команду `name` (FR-1173): им уходит `/имя`."""
    if not name or not bots:
        return set()
    return set(BotCommand.objects.filter(bot__in=bots, name=name).values_list("bot_id", flat=True))
