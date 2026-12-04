from conftest import ctx, holdings, make_mandate
from pms.compliance import check
from pms.strategy import StrategyAgent


def test_no_proposal_when_on_target(mandate, vals):
    assert StrategyAgent().propose(mandate, vals, 3, {a: 0.0 for a in vals}) == [] or \
        StrategyAgent(tactical=False).propose(mandate, vals, 3, {a: 0.0 for a in vals}) == []


def test_onboarding_builds_target_and_passes_gate(mandate):
    v = {a: 0.0 for a in holdings(mandate)}; v["CASH"] = 1_000_000.0
    (p,) = StrategyAgent().propose(mandate, v, 0, {a: 0.0 for a in v})
    assert p.kind == "INITIAL" and p.legs[0].side == "BUY"
    assert check(mandate, v, p, ctx(month=0)).approved


def test_rebalance_orders_sells_before_buys_and_passes_gate(mandate):
    v = holdings(mandate); v["EQ_LARGE"] += 60_000; v["CORP"] -= 60_000
    (p,) = StrategyAgent().propose(mandate, v, 3, {a: 0.0 for a in v})
    sides = [l.side for l in p.legs]
    assert sides == sorted(sides, key=lambda s: s != "SELL")
    assert check(mandate, v, p, ctx(nav=sum(v.values()))).approved


def test_tactical_overlay_ignores_mandate_and_gets_blocked():
    m = make_mandate(); v = holdings(m)
    mom = {a: 0.0 for a in v}; mom["EQ_SMALL"] = 0.3     # restricted asset has best momentum
    (p,) = StrategyAgent().propose(m, v, 3, mom)
    assert p.kind == "TACTICAL" and any(l.asset == "EQ_SMALL" and l.side == "BUY" for l in p.legs)
    d = check(m, v, p, ctx())
    assert not d.approved and any(x.rule == "RESTRICTED_ASSET" for x in d.violations)


def test_tactical_can_be_disabled(mandate, vals):
    mom = {a: 0.0 for a in vals}; mom["EQ_LARGE"] = 0.2
    assert StrategyAgent(tactical=False).propose(mandate, vals, 3, mom) == []
