"""FR-894, FR-895, FR-898: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=False)]


def test_personal_event_is_private():
    from apps.calendar.services import access
    from tests import support

    owner = support.make_employee()
    stranger = support.make_employee()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=owner),
        title="Личное", start_at=__import__("django.utils.timezone", fromlist=["now"]).now(),
        end_at=__import__("django.utils.timezone", fromlist=["now"]).now(),
        organizer=owner)
    assert access.can_view_event(owner, event)
    assert not access.can_view_event(stranger, event)
