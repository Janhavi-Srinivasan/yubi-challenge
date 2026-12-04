"""Compliance checker: final authority over every proposal.

Design points
-------------
* Baskets are atomic: all legs approved or none.
* ALL violations are collected (not just the first) so rejections are fully explained.
* Hard compliance rules (R*) and suitability rules (S*) are both gating.
* "Cure" semantics: if a portfolio is *already* over a state limit (e.g. market drift
  pushed equity above its cap) a trade is still allowed provided it does not worsen
  that excess. Otherwise a drifted account could never be repaired.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .config import (ANNUAL_VOL, ASSETS, EPS, EQUITY, MAX_BASKET_COST_PCT,
                     MIN_HORIZON_TO_BUY, MIN_TRADE_PCT, NON_CASH,
                     ONBOARDING_TURNOVER_CAP)
from .execution import simulate_legs
from .models import Decision, Mandate, Proposal, Violation

COMPLIANCE, SUITABILITY = "COMPLIANCE", "SUITABILITY"

RULES: Dict[str, Tuple[str, str]] = {
    "INVALID_PROPOSAL":    (COMPLIANCE, "Malformed proposal (bad client, asset, side, or notional; CASH is not tradable)"),
    "PERMITTED_ASSET":     (COMPLIANCE, "Buys only in assets on the client's permitted list"),
    "RESTRICTED_ASSET":    (COMPLIANCE, "No buys in assets on the client's restricted list"),
    "NO_SHORT":            (COMPLIANCE, "Cannot sell more than is held"),
    "CASH_SUFFICIENT":     (COMPLIANCE, "Cash (after costs) may never go negative"),
    "SINGLE_ASSET_LIMIT":  (COMPLIANCE, "Post-trade weight in any non-cash asset <= client's concentration limit"),
    "EQUITY_LIMIT":        (COMPLIANCE, "Post-trade total equity weight <= client's equity cap"),
    "MIN_LIQUIDITY":       (COMPLIANCE, "Post-trade cash weight >= client's minimum liquidity"),
    "TURNOVER_LIMIT":      (COMPLIANCE, "Monthly one-way turnover <= client's turnover cap"),
    "RISK_BUDGET":         (SUITABILITY, "Post-trade risk score <= client's risk budget"),
    "HORIZON_FIT":         (SUITABILITY, "No buys of assets that require a longer horizon than the client has"),
    "DRIFT_DIRECTION":     (SUITABILITY, "Trade may not push any asset further outside its rebalance band"),
    "COST_CAP":            (SUITABILITY, "Basket transaction cost <= 50 bps of NAV"),
    "MIN_TRADE_SIZE":      (SUITABILITY, "Each leg >= 0.1% of NAV (no churn)"),
}


@dataclass(frozen=True)
class MonthContext:
    month: int
    start_nav: float
    turnover_used: float   # one-way currency already executed this month


# --------------------------------------------------------------------------- state
def risk_score(weights: Dict[str, float]) -> float:
    return sum(weights[a] * ANNUAL_VOL[a] for a in ASSETS)


def _weights(values: Dict[str, float]) -> Dict[str, float]:
    nav = sum(values.values())
    return {a: (values[a] / nav if nav > 0 else 0.0) for a in ASSETS}


def limit_excess(m: Mandate, values: Dict[str, float]) -> Dict[str, float]:
    """Positive value = limit exceeded by that amount (in weight / risk units)."""
    w = _weights(values)
    out = {f"SINGLE_ASSET_LIMIT:{a}": w[a] - m.max_single_asset_pct for a in NON_CASH}
    out["EQUITY_LIMIT"] = sum(w[a] for a in EQUITY) - m.max_equity_pct
    out["MIN_LIQUIDITY"] = m.min_cash_pct - w["CASH"]
    out["RISK_BUDGET"] = risk_score(w) - m.max_risk_score
    return out


def _rule_of(key: str) -> str:
    return key.split(":")[0]


def _deviation(m: Mandate, values: Dict[str, float]) -> Dict[str, float]:
    w = _weights(values)
    return {a: abs(w[a] - m.target.get(a, 0.0)) for a in ASSETS}


# --------------------------------------------------------------------------- gate
def check(m: Mandate, values: Dict[str, float], p: Proposal, ctx: MonthContext) -> Decision:
    vs: List[Violation] = []
    evaluated: List[str] = []

    def add(rule: str, detail: str) -> None:
        vs.append(Violation(rule, RULES[rule][0], detail))

    pre_nav = sum(values.values())

    # ---- structural validity -------------------------------------------------
    evaluated.append("INVALID_PROPOSAL")
    if p.client_id != m.client_id:
        add("INVALID_PROPOSAL", f"proposal for {p.client_id} submitted against {m.client_id}")
    if not p.legs:
        add("INVALID_PROPOSAL", "empty basket")
    for leg in p.legs:
        if leg.asset not in ASSETS or leg.side not in ("BUY", "SELL"):
            add("INVALID_PROPOSAL", f"unknown asset/side: {leg.asset}/{leg.side}")
        elif leg.asset == "CASH":
            add("INVALID_PROPOSAL", "CASH is the settlement balance and is not directly tradable")
        if not (isinstance(leg.notional, (int, float)) and math.isfinite(leg.notional) and leg.notional > 0):
            add("INVALID_PROPOSAL", f"notional must be a positive finite number, got {leg.notional!r}")
    if pre_nav <= 0 or not math.isfinite(pre_nav):
        add("INVALID_PROPOSAL", f"portfolio NAV invalid: {pre_nav!r}")
    if vs:  # cannot safely simulate a malformed basket
        return Decision(p, False, tuple(vs), tuple(evaluated), pre_nav, pre_nav, 0.0, 0.0)

    # ---- per-leg mandate rules ----------------------------------------------
    evaluated += ["PERMITTED_ASSET", "RESTRICTED_ASSET", "HORIZON_FIT", "MIN_TRADE_SIZE"]
    for leg in p.legs:
        if leg.side == "BUY":
            if leg.asset in m.restricted_assets:
                add("RESTRICTED_ASSET", f"{leg.asset} is on {m.client_id}'s restricted list")
            if leg.asset not in m.permitted_assets:
                add("PERMITTED_ASSET", f"{leg.asset} is not on {m.client_id}'s permitted list")
            need = MIN_HORIZON_TO_BUY.get(leg.asset)
            if need is not None and m.horizon_months < need:
                add("HORIZON_FIT", f"{leg.asset} needs horizon >= {need}m; client horizon is {m.horizon_months}m")
        if leg.notional < MIN_TRADE_PCT * pre_nav - 1e-9:
            add("MIN_TRADE_SIZE", f"{leg.side} {leg.asset} {leg.notional:,.2f} < {MIN_TRADE_PCT:.1%} of NAV")

    # ---- simulate with the live execution function --------------------------
    evaluated += ["NO_SHORT", "CASH_SUFFICIENT", "COST_CAP"]
    sim = simulate_legs(values, p.legs)
    for rule, detail in sim.issues:
        add(rule, detail)
    post = sim.values
    post_nav = sum(post.values())
    if sim.cost > MAX_BASKET_COST_PCT * pre_nav + 1e-9:
        add("COST_CAP", f"cost {sim.cost:,.2f} = {sim.cost / pre_nav:.3%} of NAV exceeds {MAX_BASKET_COST_PCT:.2%}")

    # ---- turnover ------------------------------------------------------------
    evaluated.append("TURNOVER_LIMIT")
    cap = ONBOARDING_TURNOVER_CAP if ctx.month == 0 else m.max_monthly_turnover
    used = (ctx.turnover_used + sim.turnover) / ctx.start_nav
    if used > cap + EPS:
        add("TURNOVER_LIMIT", f"monthly turnover would be {used:.2%} > cap {cap:.2%}")

    # ---- state limits (with cure semantics) ---------------------------------
    evaluated += ["SINGLE_ASSET_LIMIT", "EQUITY_LIMIT", "MIN_LIQUIDITY", "RISK_BUDGET"]
    if post_nav > 0:
        pre_x, post_x = limit_excess(m, values), limit_excess(m, post)
        for key, px in post_x.items():
            if px > EPS and px > pre_x[key] + EPS:
                rule = _rule_of(key)
                label = key.split(":")[1] if ":" in key else ""
                add(rule, f"{rule}{(' ' + label) if label else ''}: post-trade excess {px:.4%} "
                          f"(pre-trade excess {max(pre_x[key], 0):.4%})")

        # ---- drift direction (per asset vs strategic target) ----------------
        evaluated.append("DRIFT_DIRECTION")
        pre_d, post_d = _deviation(m, values), _deviation(m, post)
        for a in ASSETS:
            if post_d[a] > max(m.rebalance_band, pre_d[a]) + EPS:
                add("DRIFT_DIRECTION", f"{a} would sit {post_d[a]:.2%} from target "
                                       f"(band {m.rebalance_band:.2%}, was {pre_d[a]:.2%})")

    return Decision(p, not vs, tuple(vs), tuple(evaluated), pre_nav, post_nav, sim.cost, sim.turnover)
