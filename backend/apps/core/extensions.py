"""Точки расширения ядра (PLAN-002, «Точки расширения ядра»; CONTRACT-002, § 5).

Другие приложения регистрируют функции в `AppConfig.ready()`; реестры хранят их в порядке
регистрации. Без зарегистрированных функций ядро ведёт себя как после среза 001.
Ядро не импортирует приложения, которые в нём регистрируются.
"""
import pathlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Callable, Literal, NamedTuple

from django.http import HttpRequest

if TYPE_CHECKING:
    from apps.core.models import User

POINTS = ("menu_items", "role_sources", "role_usage", "audit_labels", "staff_directory",
          "card_sections", "day_marks", "home_notices", "stand_reset",
          "unit_usage", "file_purposes", "mail_renderers", "login_links",
          "notification_kinds", "top_bar_items", "search_providers", "ticket_card_parts",
          "home_body", "unit_form_parts",
          "ticket_task_seed", "ticket_task_brief", "ticket_task_create", "ticket_task_list",
          "automation_subjects", "automation_triggers", "automation_actions", "automation_recipients",
          "approval_subjects", "task_card_parts", "task_source_seed", "task_source_brief",
          "favorite_targets", "custom_field_entities", "group_delete_guards", "working_day")

_registry: dict[str, list] = {point: [] for point in POINTS}


def _check(point: str) -> None:
    if point not in _registry:
        raise ValueError(f"Неизвестная точка расширения: {point}")


def register(point: str, func) -> None:
    """Добавляет функцию в точку; повторная регистрация той же функции игнорируется."""
    _check(point)
    if func not in _registry[point]:
        _registry[point].append(func)


def registered(point: str) -> list:
    """Копия списка функций точки в порядке регистрации.

    Функции выключенного модуля не возвращаются (PLAN-027, FR-1091): так один
    фильтр скрывает пункты меню, верхнюю панель, поставщики поиска, виды
    уведомлений и части карточек. Ошибка чтения реестра — «все включены».
    """
    _check(point)
    from apps.core.services import modules
    return [func for func in _registry[point] if modules.function_enabled(func)]


def clear() -> None:
    """Очищает все реестры."""
    for funcs in _registry.values():
        funcs.clear()


@contextmanager
def empty():
    """На время блока все реестры пусты; прежние возвращаются при выходе."""
    saved = {point: list(funcs) for point, funcs in _registry.items()}
    clear()
    try:
        yield
    finally:
        for point, funcs in saved.items():
            _registry[point][:] = funcs


@dataclass
class Preset:
    key: str
    title: str
    apply: Callable
    order: int


@dataclass
class Filter:
    name: str
    label: str
    choices: Callable
    apply: Callable


@dataclass
class Column:
    key: str
    title: str
    template: str
    order: int


@dataclass
class Button:
    title: str
    url: str
    permissions_all: tuple
    key: str


@dataclass
class StaffDirectory:
    presets: list = field(default_factory=list)
    filters: list = field(default_factory=list)
    search: Callable | None = None
    columns: list = field(default_factory=list)
    buttons: list = field(default_factory=list)


@dataclass
class CardSection:
    key: str
    tab: str
    order: int
    template: str
    context: dict = field(default_factory=dict)


@dataclass
class FilePurpose:
    """Назначение файла в хранилище: как приложение обрабатывает итог проверки на вирусы."""
    purpose: str
    still_waiting: Callable
    clean: Callable
    found: Callable


@dataclass
class MailRenderer:
    """Сборка письма приложения в момент отправки: `render(MailMessage, context) -> Rendered`."""
    prefix: str
    render: Callable


class Rendered(NamedTuple):
    """Готовое письмо: текст и вложения (имя и путь файла в томе `protected`)."""
    body: str
    attachments: list[tuple[str, pathlib.Path]]


@dataclass(frozen=True)
class Draft:
    """Черновик уведомления: кому, строка текста, ссылка внутри портала, ссылка на объект для «прочитано»."""
    user_id: int
    text: str
    url: str
    object_ref: str = ""


def _no_drafts(event: str, data: dict) -> list:
    return []


def _always(*args) -> bool:
    return True


@dataclass(frozen=True)
class NotificationKind:
    """Вид уведомления (PLAN-004, «Точки расширения ядра и шина событий»; CONTRACT-004, § 3.1).

    `build(event, data)` возвращает список `Draft`; `available(user)` — показывать ли строку вида
    сотруднику; `still_relevant(user_id, object_ref)` — проверка перед письмом и сводкой;
    `external_text_of(object_ref)` — внешний текст по ссылке на объект (`None` — прежний `external_text`);
    `channels` — допустимые каналы вида (`None` — все); `coalesce_text(user_id, object_ref, since)` — текст
    непрочитанного при склейке (`None` — прежнее поведение, текст не меняется).
    """
    code: str
    title: str
    module: str
    events: tuple[str, ...] = ()
    build: Callable[[str, dict], list] = _no_drafts
    external_text: str = ""
    default_channels: tuple[str, ...] = ("portal",)
    mandatory: bool = False
    available: Callable = _always
    still_relevant: Callable[[int, str], bool] = _always
    order: int = 0
    coalesce: bool = False
    external_text_of: Callable[[str], str] | None = None
    channels: tuple[str, ...] | None = None
    coalesce_text: Callable[[int, str, datetime], str] | None = None
    once: bool = False


@dataclass(frozen=True)
class TopBarItem:
    """Элемент верхней панели перед ссылками профиля: шаблон и контекст по запросу."""
    key: str
    order: int
    template: str
    context: Callable[[HttpRequest], dict]


@dataclass(frozen=True)
class ParsedQuery:
    """Разобранный запрос поиска (PLAN-005, «Сквозной поиск»): слова, номер, строка `to_tsquery`, подсказка.

    `hint` — `""` (разбор удался), `"short"` или `"long"`; разбор делает `search.parse`.
    `text` — исходная строка запроса без крайних пробелов (пустая при `hint` `"short"` и `"long"`).
    """
    words: list[str]
    number: int | None = None
    raw: str = ""
    hint: str = ""
    text: str = ""


@dataclass(frozen=True)
class SearchRow:
    """Строка выдачи поиска; непустой `template` — свой шаблон строки с контекстом `context`; `pinned` — строка над
    основными (строка заявки по номеру), в `limit` и `offset` не считается (CONTRACT-005, раздел 17 п. 73)."""
    title: str
    subtitle: str
    url: str
    template: str = ""
    context: dict | None = None
    pinned: bool = False


@dataclass(frozen=True)
class SearchProvider:
    """Группа выдачи поиска (PLAN-005, FR-445).

    `search(user, parsed, limit, offset)` — строки группы; `count(user, parsed)` — `(число, больше_потолка)`;
    `available(user)` — показывать ли группу сотруднику.
    """
    key: str
    title: str
    order: int
    search: Callable[["User", ParsedQuery, int, int], list[SearchRow]]
    count: Callable[["User", ParsedQuery], tuple[int, bool]]
    available: Callable[["User"], bool]


@dataclass(frozen=True)
class UnitFormPart:
    """Поле формы узла структуры (PLAN-008, «Точки расширения ядра и шина событий»; CONTRACT-008, § 3.1).

    `render(request, unit)` возвращает фрагмент HTML или пустую строку — «ничего».
    `on_saved(unit, post, actor, ip=None)` вызывается после `create_unit`/`update_unit`; каждый обработчик
    работает в собственном `transaction.atomic()`: сбой откатывает только его работу и не отменяет сохранение узла.
    """
    key: str
    order: int
    render: Callable[[HttpRequest, "Unit"], str]
    on_saved: Callable[..., None]


@dataclass(frozen=True)
class TicketRef:
    """Заявка для частей карточки: номер и признаки, нужные модулю, без модели `Ticket`."""
    number: int
    closed: bool
    has_resolution: bool
    pk: int = 0


@dataclass(frozen=True)
class TicketCardPart:
    """Часть карточки заявки (PLAN-005, FR-432): раздел, кнопка закрытой заявки или инструмент комментария.

    `render(request, ticket_ref)` возвращает фрагмент HTML или `None` (пустую строку) — «ничего».
    """
    key: str
    kind: Literal["section", "closed_action", "comment_tool"]
    order: int
    render: Callable[[HttpRequest, TicketRef], str | None]


@dataclass(frozen=True)
class TaskRef:
    """Задача для частей карточки: номер и признак удаления, без модели `Task`."""
    number: int
    deleted: bool = False


@dataclass(frozen=True)
class TaskCardPart:
    """Часть карточки задачи: раздел, который рисует чужое приложение.

    `render(request, task_ref)` возвращает фрагмент HTML или `None` (пустую строку) — «ничего».
    """
    key: str
    order: int
    render: Callable[[HttpRequest, TaskRef], str | None]


@dataclass(frozen=True)
class FavoriteTarget:
    """Цель личного избранного (PLAN-027, FR-1078/FR-1079).

    `resolve(user, object_id)` возвращает `(заголовок, адрес)` для доступного объекта и `None`,
    если объект удалён, скрыт правами или не существует. Ссылки на модель чужого приложения нет.
    """
    key: str
    title: str
    resolve: Callable[["User", int], tuple[str, str] | None]


@dataclass(frozen=True)
class CustomFieldEntity:
    """Сущность пользовательских полей (PLAN-027, FR-1094/FR-1096).

    `exists(object_id)` — есть ли запись; `card_template` и `context(object_id)` рисуют значения
    в карточке модуля-владельца. Ядро хранит определения и значения, модели чужого приложения — нет.
    """
    key: str
    title: str
    exists: Callable[[int], bool]
    card_template: str = ""
    context: Callable[[int], dict] = dict
