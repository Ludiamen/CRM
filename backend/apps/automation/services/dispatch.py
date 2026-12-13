"""Диспетчер события: роботы стадии, затем правила (PLAN-039, T-39010; FR-1257)."""
from . import chain, rules, stage_robots


def dispatch(subject_type: str, subject_id: int, trigger: str, event_id: str, data: dict | None = None) -> int:
    """Одна цепочка на событие: сначала роботы стадии, затем правила."""
    token = chain.start(subject_type, subject_id) if chain.current() is None else None
    try:
        if trigger == stage_robots.EVENT:
            stage_robots.on_event(subject_type, subject_id, trigger, event_id, data)
        return rules.on_event(subject_type, subject_id, trigger, event_id, data)
    finally:
        if token is not None:
            chain.reset(token)