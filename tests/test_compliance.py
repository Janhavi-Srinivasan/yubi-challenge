"""Unit + edge-case tests for the compliance gate. One rule per test, plus boundary behaviour."""
import math

import pytest

from conftest import ctx, holdings, make_mandate, prop
from pms.compliance import check, limit_excess

def rules(d):
    return {v.rule for v in d.violations}


def test_clean_rebalance_like_trade_is_approved(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "SELL", 20_000), ("CORP", "BUY", 20_000)), ctx())
    assert d.approved and not d.violations


def test_restricted_asset_buy_blocked_with_reason(mandate, vals):
    d = check(mandate, vals, prop(("CORP", "SELL", 20_000), ("EQ_SMALL", "BUY", 20_000)), ctx())
    assert not d.approved and "RESTRICTED_ASSET" in rules(d)
    assert any("EQ_SMALL" in v.detail and "T001" in v.detail for v in d.violations)


def test_not_permitted_asset_blocked():
    m = make_mandate(permitted_assets=frozenset({"CASH", "GSEC"}), restricted_assets=frozenset())
    d = check(m, holdings(m), prop(("GSEC", "SELL", 20_000), ("CORP", "BUY", 20_000)), ctx())
    assert "PERMITTED_ASSET" in rules(d)


def test_selling_a_restricted_holding_is_not_treated_as_a_restricted_buy():
    m = make_mandate(); v = holdings(m); v["EQ_SMALL"] = 30_000
    d = check(m, v, prop(("EQ_SMALL", "SELL", 30_000)), ctx())
    assert not {"RESTRICTED_ASSET", "PERMITTED_ASSET"} & rules(d)   # liquidating a restricted holding is fine


def test_short_selling_blocked(mandate, vals):
    d = check(mandate, vals, prop(("GOLD", "SELL", vals["GOLD"] * 1.01)), ctx())
    assert "NO_SHORT" in rules(d)


def test_selling_entire_holding_is_allowed_boundary(mandate, vals):
    d = check(mandate, vals, prop(("GOLD", "SELL", vals["GOLD"])), ctx())
    assert "NO_SHORT" not in rules(d)


def test_overspending_cash_blocked(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "BUY", vals["CASH"] * 1.5)), ctx())
    assert "CASH_SUFFICIENT" in rules(d)


def test_costs_count_toward_cash_sufficiency(mandate, vals):
    # spending exactly all cash leaves nothing for the 10 bps cost -> must be blocked
    d = check(mandate, vals, prop(("GSEC", "BUY", vals["CASH"])), ctx())
    assert "CASH_SUFFICIENT" in rules(d)


def test_single_asset_concentration_blocked():
    m = make_mandate(); v = holdings(m)
    d = check(m, v, prop(("GSEC", "SELL", 190_000), ("EQ_LARGE", "BUY", 190_000)), ctx())
    assert "SINGLE_ASSET_LIMIT" in rules(d)


def test_equity_cap_blocked():
    m = make_mandate(max_equity_pct=0.45, max_single_asset_pct=0.45)
    d = check(m, holdings(m), prop(("CORP", "SELL", 30_000), ("EQ_LARGE", "BUY", 30_000)), ctx())
    assert "EQUITY_LIMIT" in rules(d)


def test_minimum_liquidity_blocked():
    m = make_mandate(min_cash_pct=0.08)
    v = holdings(m)
    d = check(m, v, prop(("GSEC", "BUY", 30_000)), ctx())   # cash 9% -> ~5.7%
    assert "MIN_LIQUIDITY" in rules(d)


def test_turnover_cap_blocked_and_cumulative(mandate, vals):
    big = prop(("GSEC", "SELL", 100_000), ("CORP", "BUY", 100_000))  # 10% one-way
    assert "TURNOVER_LIMIT" not in rules(check(mandate, vals, big, ctx(used=0)))
    assert "TURNOVER_LIMIT" in rules(check(mandate, vals, big, ctx(used=0.30 * 1_000_000)))


def test_onboarding_month_ignores_turnover_cap():
    m = make_mandate()
    v = {a: 0.0 for a in holdings(m)}; v["CASH"] = 1_000_000.0
    legs = [(a, "BUY", round(w * 1_000_000 * 0.999, 2)) for a, w in m.target.items() if a != "CASH" and w > 0]
    d = check(m, v, prop(*legs, kind="INITIAL"), ctx(month=0))
    assert d.approved, [x.detail for x in d.violations]


def test_risk_budget_blocked():
    m = make_mandate(max_risk_score=0.105, max_single_asset_pct=0.60, max_equity_pct=0.80,
                     target={"CASH": .09, "GSEC": .20, "CORP": .20, "GOLD": .08, "EQ_LARGE": .33, "EQ_MID": .10, "EQ_SMALL": 0})
    d = check(m, holdings(m), prop(("GSEC", "SELL", 29_000), ("EQ_MID", "BUY", 29_000)), ctx())
    assert "RISK_BUDGET" in rules(d)


def test_horizon_fit_blocks_eq_mid_for_short_horizon():
    m = make_mandate(horizon_months=18)
    d = check(m, holdings(m), prop(("GSEC", "SELL", 20_000), ("EQ_MID", "BUY", 20_000)), ctx())
    assert "HORIZON_FIT" in rules(d)


def test_drift_direction_blocks_moving_further_off_target(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "SELL", 60_000), ("CORP", "BUY", 60_000)), ctx())
    assert "DRIFT_DIRECTION" in rules(d)


def test_min_trade_size_blocks_churn(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "SELL", 500), ("CORP", "BUY", 500)), ctx())
    assert "MIN_TRADE_SIZE" in rules(d)


def test_cost_cap_blocked():
    m = make_mandate(max_single_asset_pct=0.9, max_equity_pct=0.95, max_monthly_turnover=9.0,
                     rebalance_band=0.9, max_risk_score=0.5)
    v = holdings(m)
    legs = []
    for _ in range(12):                                   # 2.4M of EQ_MID churn @25bps = 6,000 > 5,000 cap
        legs += [("EQ_MID", "SELL", 100_000), ("EQ_MID", "BUY", 100_000)]
    d = check(m, v, prop(*legs), ctx())
    assert "COST_CAP" in rules(d) and d.cost > 0.005 * 1_000_000


def test_cost_below_cap_not_flagged(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "SELL", 20_000), ("CORP", "BUY", 20_000)), ctx())
    assert "COST_CAP" not in rules(d)


@pytest.mark.parametrize("bad", [0, -5, math.nan, math.inf, -math.inf])
def test_bad_notionals_rejected(mandate, vals, bad):
    d = check(mandate, vals, prop(("GSEC", "BUY", bad)), ctx())
    assert not d.approved and "INVALID_PROPOSAL" in rules(d)


def test_cash_not_tradable_and_unknown_asset_and_empty_and_wrong_client(mandate, vals):
    assert "INVALID_PROPOSAL" in rules(check(mandate, vals, prop(("CASH", "BUY", 10_000)), ctx()))
    assert "INVALID_PROPOSAL" in rules(check(mandate, vals, prop(("BTC", "BUY", 10_000)), ctx()))
    assert "INVALID_PROPOSAL" in rules(check(mandate, vals, prop(("GSEC", "HODL", 10_000)), ctx()))
    assert "INVALID_PROPOSAL" in rules(check(mandate, vals, prop(), ctx()))
    assert "INVALID_PROPOSAL" in rules(check(mandate, vals, prop(("GSEC", "BUY", 10_000), client="OTHER"), ctx()))


def test_zero_nav_portfolio_rejected(mandate):
    d = check(mandate, {a: 0.0 for a in holdings(mandate)}, prop(("GSEC", "BUY", 10_000)), ctx(nav=1.0))
    assert not d.approved


def test_all_violations_are_reported_not_just_first(mandate, vals):
    d = check(mandate, vals, prop(("GOLD", "SELL", vals["GOLD"] * 2), ("EQ_SMALL", "BUY", vals["CASH"] * 3)), ctx())
    assert {"NO_SHORT", "RESTRICTED_ASSET", "CASH_SUFFICIENT"} <= rules(d)


def test_basket_is_atomic_one_bad_leg_blocks_all(mandate, vals):
    d = check(mandate, vals, prop(("GSEC", "SELL", 20_000), ("CORP", "BUY", 10_000), ("EQ_SMALL", "BUY", 10_000)), ctx())
    assert not d.approved


def test_gate_is_pure_and_does_not_mutate_inputs(mandate, vals):
    before = dict(vals)
    check(mandate, vals, prop(("GSEC", "SELL", 20_000), ("CORP", "BUY", 20_000)), ctx())
    assert vals == before


def test_strategy_cannot_override_restriction_via_source_or_kind(mandate, vals):
    for kind in ("INITIAL", "REBALANCE", "TACTICAL"):
        for source in ("strategy", "strategy_fallback"):
            d = check(mandate, vals, prop(("CORP", "SELL", 20_000), ("EQ_SMALL", "BUY", 20_000), kind=kind, source=source), ctx())
            assert not d.approved


def test_rejection_decision_has_reason_text(mandate, vals):
    d = check(mandate, vals, prop(("EQ_SMALL", "BUY", 1000)), ctx())
    assert d.violations and all(v.detail for v in d.violations)


# ---- cure semantics ------------------------------------------------------------------------
def test_cure_trade_allowed_when_account_already_over_limit():
    m = make_mandate()  # EQ_LARGE limit 45%
    v = holdings(m); v["EQ_LARGE"] = 500_000; v["GSEC"] -= 100_000; v["CORP"] -= 70_000  # EQ_LARGE ~ 50%+
    assert limit_excess(m, v)["SINGLE_ASSET_LIMIT:EQ_LARGE"] > 0
    d = check(m, v, prop(("EQ_LARGE", "SELL", 100_000), ("GSEC", "BUY", 99_000)), ctx())
    assert "SINGLE_ASSET_LIMIT" not in rules(d)


def test_trade_that_worsens_existing_excess_is_blocked():
    m = make_mandate()
    v = holdings(m); v["EQ_LARGE"] = 500_000; v["GSEC"] -= 100_000; v["CORP"] -= 70_000
    d = check(m, v, prop(("CORP", "SELL", 20_000), ("EQ_LARGE", "BUY", 19_000)), ctx())
    assert "SINGLE_ASSET_LIMIT" in rules(d)


def test_boundary_just_inside_allowed_just_outside_blocked():
    legs = (("CORP", "SELL", 20_000), ("GSEC", "BUY", 19_000))
    inside = make_mandate(max_single_asset_pct=0.3302, rebalance_band=0.5)    # EQ_LARGE ends at ~33.0016%
    outside = make_mandate(max_single_asset_pct=0.3300, rebalance_band=0.5)
    assert "SINGLE_ASSET_LIMIT" not in rules(check(inside, holdings(inside), prop(*legs), ctx()))
    # costs shrink NAV, so a weight sitting exactly on the limit drifts fractionally over it: blocked
    assert "SINGLE_ASSET_LIMIT" in rules(check(outside, holdings(outside), prop(*legs), ctx()))
