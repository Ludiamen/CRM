"""NFR-755: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


def test_month_page_query_budget(client, django_assert_num_queries):
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    with django_assert_num_queries(12):
        response = client.get("/meetings/?view=month")
    assert response.status_code == 200 and "Месяц" in response.content.decode()
