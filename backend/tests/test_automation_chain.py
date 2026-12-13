"""Красные контракты цепочки правил и роботов (T-13006, T-39001; FR-806, FR-818, FR-1257)."""
import pytest

pytestmark = pytest.mark.django_db


def test_chain_depth_three_stops_and_same_rule_does_not_repeat():
    from apps.automation.services import chain

    token = chain.start("ticket", 1)
    try:
        assert chain.depth() == 1
        with chain.child():
            assert chain.depth() == 2
            with chain.child():
                assert chain.depth() == 3
                assert chain.can_run("rule", 1) is True
                with chain.child():
                    assert chain.depth() == 4
                    assert chain.can_run("rule", 1) is False
    finally:
        chain.reset(token)


def test_chain_keys_are_kind_and_number():
    from apps.automation.services import chain

    token = chain.start("task", 1)
    try:
        chain.mark("rule", 1)
        assert chain.can_run("rule", 1) is False
        assert chain.can_run("robot", 1) is True
    finally:
        chain.reset(token)


def test_chain_action_budget_is_twenty_per_chain():
    from apps.automation.services import chain

    token = chain.start("task", 1)
    try:
        for _ in range(chain.MAX_ACTIONS):
            assert chain.can_action() is True
            chain.count_action()
        assert chain.can_action() is False
        assert chain.action_budget() == 0
    finally:
        chain.reset(token)


def test_action_budget_resets_in_new_chain():
    from apps.automation.services import chain

    token = chain.start("task", 1)
    try:
        for _ in range(chain.MAX_ACTIONS):
            chain.count_action()
        assert chain.can_action() is False
    finally:
        chain.reset(token)
    token = chain.start("task", 1)
    try:
        assert chain.can_action() is True
    finally:
        chain.reset(token)

def test_action_budget_survives_leaving_child():
    """Бюджет общий на цепочку: выход из `child()` не возвращает счётчик."""
    from apps.automation.services import chain

    token = chain.start("task", 1)
    try:
        with chain.child("rule", 1):
            for _ in range(12):
                chain.count_action()
        with chain.child("rule", 2):
            for _ in range(8):
                assert chain.can_action() is True
                chain.count_action()
            assert chain.can_action() is False
        assert chain.action_budget() == 0
    finally:
        chain.reset(token)
