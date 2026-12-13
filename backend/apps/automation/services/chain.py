"""Контекст цепочки правил и роботов (PLAN-013 T-13022; PLAN-039 T-39003).

Глубина не больше 3; ни правило, ни робот не выполняются повторно в своей
цепочке; действий на цепочку — не больше 20 (FR-806). Ключ цепочки — пара
`(вид, номер)`: `("rule", pk)` или `("robot", pk)`.

Бюджет действий хранится в изменяемом списке `spent` и переживает входы в
`child()`: `replace` копирует ссылку, поэтому все уровни цепочки видят один
счётчик. Иначе выход из `child()` откатывал бы бюджет к родительскому.
"""
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace

MAX_DEPTH = 3
MAX_ACTIONS = 20
_ctx: ContextVar = ContextVar("automation_chain", default=None)


@dataclass(frozen=True)
class Chain:
    id: uuid.UUID
    depth: int
    keys: frozenset
    root_run_id: uuid.UUID | None = None
    spent: list[int] = field(default_factory=lambda: [0])


def start(subject_type: str, subject_id: int, *, root_run_id=None) -> object:
    """Начать цепочку; вернуть токен для `reset`."""
    return _ctx.set(Chain(uuid.uuid4(), 1, frozenset(), root_run_id, [0]))


def reset(token) -> None:
    _ctx.reset(token)


@contextmanager
def child(kind: str | None = None, key: int | None = None):
    """Войти в следующий уровень; правило или робот помечается в цепочке."""
    current = _ctx.get()
    if current is None:
        yield None
        return
    keys = current.keys | ({(kind, key)} if kind is not None and key is not None else set())
    token = _ctx.set(replace(current, depth=current.depth + 1, keys=frozenset(keys)))
    try:
        yield _ctx.get()
    finally:
        _ctx.reset(token)


def current() -> Chain | None:
    return _ctx.get()


def depth() -> int:
    chain = _ctx.get()
    return chain.depth if chain is not None else 0


def chain_id():
    chain = _ctx.get()
    return chain.id if chain is not None else None


def can_run(kind: str, key: int) -> bool:
    chain = _ctx.get()
    if chain is None:
        return True
    return chain.depth <= MAX_DEPTH and (kind, key) not in chain.keys


def mark(kind: str, key: int) -> None:
    chain = _ctx.get()
    if chain is not None and (kind, key) not in chain.keys:
        _ctx.set(replace(chain, keys=frozenset(chain.keys | {(kind, key)})))


def can_action() -> bool:
    """Есть ли ещё бюджет действий в цепочке."""
    chain = _ctx.get()
    return chain is None or chain.spent[0] < MAX_ACTIONS


def count_action() -> None:
    chain = _ctx.get()
    if chain is not None:
        chain.spent[0] += 1


def action_budget() -> int:
    chain = _ctx.get()
    return MAX_ACTIONS - (chain.spent[0] if chain is not None else 0)
