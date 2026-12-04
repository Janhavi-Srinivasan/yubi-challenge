import pytest

from conftest import holdings, make_mandate
from pms.config import COST_BPS
from pms.execution import apply_approved, simulate_legs
from pms.models import Trade


def test_cost_math_and_nav_conservation():
    v = holdings(make_mandate())
    res = simulate_legs(v, [Trade("EQ_LARGE", "SELL", 100_000), Trade("EQ_MID", "BUY", 90_000)])
    expected_cost = 100_000 * 10 / 1e4 + 90_000 * 25 / 1e4
    assert res.cost == pytest.approx(expected_cost)
    assert sum(res.values.values()) == pytest.approx(sum(v.values()) - expected_cost)
    assert res.turnover == pytest.approx(95_000)


def test_input_not_mutated():
    v = holdings(make_mandate()); before = dict(v)
    simulate_legs(v, [Trade("GSEC", "SELL", 1000)])
    assert v == before


def test_apply_approved_refuses_bad_basket():
    with pytest.raises(RuntimeError):
        apply_approved(holdings(make_mandate()), [Trade("GOLD", "SELL", 10 ** 9)])


def test_cash_asset_has_zero_cost():
    assert COST_BPS["CASH"] == 0
