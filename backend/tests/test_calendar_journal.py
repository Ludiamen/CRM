"""FR-939, FR-940: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_journal_has_no_event_title():
    from apps.calendar import audit_labels

    labels = audit_labels.audit_labels()
    assert "calendar.event_created" in labels["actions"]
