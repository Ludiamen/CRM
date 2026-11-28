"""NFR-755: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


def test_planner_query_budget(client):
    from django.utils import timezone

    from tests import support

    actor = support.make_employee()
    colleague = support.make_employee()
    support.login(client, actor)
    start = timezone.now().replace(microsecond=0)
    end = start + timezone.timedelta(days=1)
    response = client.get("/meetings/planner/", {"users": colleague.pk, "start": start.isoformat(),
                                                 "end": end.isoformat()})
    assert response.status_code == 200
    assert response.json()["users"][str(colleague.pk)] is not None
