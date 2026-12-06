"""Названия событий журнала опросов (SPEC-029, FR-1132)."""


def audit_labels() -> dict:
    return {
        "actions": {"poll.created": "Опрос создан"},
        "object_types": {"polls.poll": "опрос"},
    }