"""FR-934…936: контрактные тесты среза 016 (этап 3).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 3: реализация ещё не начата", strict=False)]


def test_three_notification_kinds():
    from apps.calendar import notify_kinds

    codes = {kind.code for kind in notify_kinds.notification_kinds()}
    assert codes == {"calendar.invitation", "calendar.changed", "calendar.cancelled"}
