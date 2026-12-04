"""Property / invariant tests: fuzz the gate, then run full simulations under varied conditions."""
import math
import os
import random

import pytest

from conftest import ctx
from pms.audit import AuditLog
from pms.clients import generate_clients
from pms.compliance import check, limit_excess
from pms.config import ASSETS, COST_BPS, EPS
from pms.data import synthetic
from pms.models import Proposal, Trade
from pms.orchestrator import Simulation
from pms.execution import apply_approved
from pms.verify import verify_file


def _random_proposal(rng, m, cid):
    n = rng.randint(1, 4)
    legs = tuple(Trade(rng.choice(ASSETS[1:] if rng.random() < .95 else ASSETS), rng.choice(("BUY", "SELL")),
                       round(rng.choice([rng.uniform(1, 400_000), rng.uniform(0, 5_000)]), 2)) for _ in range(n))
    return Proposal("F", cid, "TACTICAL", "strategy", legs)


def test_fuzz_gate_never_approves_anything_that_breaks_an_invariant():
    rng = random.Random(99)
    approved = 0
    for m in generate_clients(50, 2024):
        for _ in range(120):
            v = {a: m.target[a] * m.initial_capital * rng.uniform(0.7, 1.3) for a in ASSETS}
            nav = sum(v.values())
            used = rng.choice([0.0, 0.2 * nav, 0.34 * nav])
            d = check(m, v, _random_proposal(rng, m, m.client_id), ctx(month=3, nav=nav, used=used))
            assert d.approved == (not d.violations)
            if not d.approved:
                assert d.violations
                continue
            approved += 1
            res = apply_approved(v, d.proposal.legs)
            assert all(x >= -1e-6 for x in res.values.values())                       # no short / negative cash
            assert sum(res.values.values()) == pytest.approx(nav - res.cost, rel=1e-12)   # NAV only falls by cost
            for leg in d.proposal.legs:
                if leg.side == "BUY":
                    assert leg.asset in m.permitted_assets and leg.asset not in m.restricted_assets
            pre, post = limit_excess(m, v), limit_excess(m, res.values)
            assert all(post[k] <= EPS or post[k] <= pre[k] + EPS for k in post)        # never worsens a limit
            assert (used + res.turnover) / nav <= m.max_monthly_turnover + EPS
    assert approved > 50    # the fuzzer must actually exercise the approval path


def _run(tmp_path, n=50, seed=1, headroom=0.08, **kw):
    path = str(tmp_path / "a.jsonl")
    res = Simulation(generate_clients(n, 2024, headroom), synthetic(24, seed=seed), 24, audit=AuditLog(path), **kw).run()
    return res, verify_file(path), path


def test_full_50_client_24_month_run_has_zero_breaches(tmp_path):
    res, ver, _ = _run(tmp_path)
    assert len(res.mandates) == 50 and all(len(s.nav) == 25 for s in res.stats.values())
    assert not ver.compliance_breaches and not ver.unsuitable_trades
    assert ver.eom_limit_breaches == 0 and ver.state_mismatches == 0 and ver.passed
    assert ver.adversarial_total == 50 * 24 and ver.adversarial_executed == 0


def test_every_injected_invalid_proposal_blocked_for_the_intended_reason(tmp_path):
    res, ver, _ = _run(tmp_path)
    adv = [d for d in res.decisions if d["proposal"]["kind"] == "ADVERSARIAL"]
    assert len(adv) == 1200
    for d in adv:
        assert not d["approved"]
        assert d["proposal"]["expected_rule"] in {v["rule"] for v in d["violations"]}
    assert {d["proposal"]["expected_rule"] for d in adv} == {
        "RESTRICTED_ASSET", "PERMITTED_ASSET", "SINGLE_ASSET_LIMIT", "NO_SHORT", "CASH_SUFFICIENT", "MIN_LIQUIDITY"}


def test_portfolio_accounting_invariants_every_month(tmp_path):
    res, _, path = _run(tmp_path, n=20)
    from pms.audit import read_log
    for r in read_log(path):
        if r["type"] == "snapshot":
            assert all(x >= -1e-6 for x in r["values"].values())
            assert math.isclose(sum(r["values"].values()), r["nav"], rel_tol=1e-12)
            assert r["eom_limit_excess"] == {}


def test_simulation_is_deterministic(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    _, _, p1 = _run(tmp_path / "a", n=10); _, _, p2 = _run(tmp_path / "b", n=10)
    assert open(p1).read() == open(p2).read()


@pytest.mark.parametrize("seed", range(8))
def test_zero_breaches_across_market_seeds(tmp_path, seed):
    assert _run(tmp_path, n=25, seed=seed)[1].passed


@pytest.mark.parametrize("headroom", [0.04, 0.03])
def test_zero_breaches_under_tight_limits_and_cures_are_exercised(tmp_path, headroom):
    res, ver, _ = _run(tmp_path, seed=3, headroom=headroom)
    assert ver.passed, (ver.compliance_breaches[:3], ver.unsuitable_trades[:3], ver.eom_limit_breaches)
    assert sum(s.passive_excursions for s in res.stats.values()) > 0   # market really pushed accounts over limits


def test_no_crisis_and_no_tactical_variants_pass(tmp_path):
    from pms.strategy import StrategyAgent
    res = Simulation(generate_clients(20, 7), synthetic(24, seed=2, crisis=False), 24, StrategyAgent(tactical=False),
                     AuditLog(str(tmp_path / "v.jsonl")), adversarial_tests=False).run()
    assert verify_file(str(tmp_path / "v.jsonl")).passed
    assert not any(d["proposal"]["kind"] == "TACTICAL" for d in res.decisions)


def test_organic_blocks_occur_because_strategy_is_account_unaware(tmp_path):
    res, _, _ = _run(tmp_path)
    organic = [d for d in res.decisions if not d["approved"] and d["proposal"]["source"] == "strategy"]
    rules = {v["rule"] for d in organic for v in d["violations"]}
    assert organic and {"RESTRICTED_ASSET", "PERMITTED_ASSET"} & rules
