"""Independent post-hoc verifier.

Reads ONLY the audit log (mandates, market returns, approved baskets), replays every account from
scratch with its own arithmetic and its own rule implementation (nothing imported from compliance.py
or execution.py), and counts:
  * compliance breaches   - executed baskets violating a hard client rule
  * unsuitable trades     - executed baskets violating a suitability criterion
  * unexplained rejections- rejected baskets with no recorded reason
  * state mismatches      - replayed NAV differs from what the simulator recorded
  * eom_limit_breaches    - month-end snapshots with any limit exceeded
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from .audit import read_log, verify_chain

A = ("CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID", "EQ_SMALL")
EQ = ("EQ_LARGE", "EQ_MID", "EQ_SMALL")
VOL = {"CASH": .005, "GSEC": .04, "CORP": .05, "GOLD": .15, "EQ_LARGE": .16, "EQ_MID": .20, "EQ_SMALL": .25}
BPS = {"CASH": 0, "GSEC": 10, "CORP": 15, "GOLD": 20, "EQ_LARGE": 10, "EQ_MID": 25, "EQ_SMALL": 40}
HORIZON_NEEDED = {"EQ_MID": 24, "EQ_SMALL": 36}
TOL = 1e-9


@dataclass
class Report:
    chain_ok: bool = False
    chain_msg: str = ""
    executed_baskets: int = 0
    rejected_baskets: int = 0
    compliance_breaches: List[str] = field(default_factory=list)
    unsuitable_trades: List[str] = field(default_factory=list)
    unexplained_rejections: int = 0
    state_mismatches: int = 0
    eom_limit_breaches: int = 0
    adversarial_executed: int = 0
    adversarial_blocked_with_expected_rule: int = 0
    adversarial_total: int = 0

    @property
    def passed(self) -> bool:
        return (self.chain_ok and not self.compliance_breaches and not self.unsuitable_trades
                and self.unexplained_rejections == 0 and self.state_mismatches == 0
                and self.eom_limit_breaches == 0 and self.adversarial_executed == 0
                and self.adversarial_blocked_with_expected_rule == self.adversarial_total)


def _w(v: Dict[str, float]) -> Dict[str, float]:
    n = sum(v.values())
    return {a: v[a] / n for a in A}


def _excess(m: dict, v: Dict[str, float]) -> Dict[str, float]:
    w = _w(v)
    ex = {f"single:{a}": w[a] - m["max_single_asset_pct"] for a in A if a != "CASH"}
    ex["equity"] = sum(w[a] for a in EQ) - m["max_equity_pct"]
    ex["liquidity"] = m["min_cash_pct"] - w["CASH"]
    ex["risk"] = sum(w[a] * VOL[a] for a in A) - m["max_risk_score"]
    return ex


def _replay_basket(v: Dict[str, float], legs: List[dict]):
    v = dict(v)
    cost = turn = 0.0
    neg = []
    for L in legs:
        c = L["notional"] * BPS[L["asset"]] / 1e4
        cost += c
        turn += L["notional"] / 2
        if L["side"] == "SELL":
            v[L["asset"]] -= L["notional"]
            v["CASH"] += L["notional"] - c
        else:
            v["CASH"] -= L["notional"] + c
            v[L["asset"]] += L["notional"]
        neg += [a for a in A if v[a] < -1e-6]
    return v, cost, turn, sorted(set(neg))


def verify_file(path: str) -> Report:
    recs = read_log(path)
    r = Report()
    r.chain_ok, r.chain_msg = verify_chain(recs)
    mandates: Dict[str, dict] = {}
    vals: Dict[str, Dict[str, float]] = {}
    turn_used: Dict[tuple, float] = {}
    start_nav: Dict[tuple, float] = {}

    for rec in recs:
        ty = rec["type"]
        if ty == "client_onboarded":
            m = rec["mandate"]
            mandates[m["client_id"]] = m
            vals[m["client_id"]] = {a: (m["initial_capital"] if a == "CASH" else 0.0) for a in A}
        elif ty == "market":
            for cid in vals:
                for a in A:
                    vals[cid][a] *= 1.0 + rec["returns"][a]
        elif ty == "decision":
            cid, t = rec["client_id"], rec["month"]
            m, v = mandates[cid], vals[cid]
            key = (cid, t)
            start_nav.setdefault(key, sum(v.values()))
            turn_used.setdefault(key, 0.0)
            prop = rec["proposal"]
            if prop["kind"] == "ADVERSARIAL":
                r.adversarial_total += 1
                if rec["approved"]:
                    r.adversarial_executed += 1
                elif prop["expected_rule"] in {x["rule"] for x in rec["violations"]}:
                    r.adversarial_blocked_with_expected_rule += 1
            if not rec["approved"]:
                r.rejected_baskets += 1
                if not rec["violations"]:
                    r.unexplained_rejections += 1
                continue
            r.executed_baskets += 1
            tag = f"{prop['proposal_id']}"
            post, cost, turn, neg = _replay_basket(v, prop["legs"])
            nav = sum(v.values())
            hard, soft = [], []
            for L in prop["legs"]:
                if L["side"] == "BUY":
                    if L["asset"] in m["restricted_assets"] or L["asset"] not in m["permitted_assets"]:
                        hard.append(f"{tag}: buy of non-permitted/restricted {L['asset']}")
                    need = HORIZON_NEEDED.get(L["asset"])
                    if need and m["horizon_months"] < need:
                        soft.append(f"{tag}: horizon fit {L['asset']}")
                if L["asset"] == "CASH":
                    hard.append(f"{tag}: direct CASH trade")
                if L["notional"] < 0.001 * nav - 1e-9:
                    soft.append(f"{tag}: sub-minimum leg")
            if neg:
                hard.append(f"{tag}: negative holding/cash in {neg}")
            cap = 1.0 if t == 0 else m["max_monthly_turnover"]
            if (turn_used[key] + turn) / start_nav[key] > cap + TOL:
                hard.append(f"{tag}: turnover cap")
            pre_x, post_x = _excess(m, v), _excess(m, post)
            for k, px in post_x.items():
                if px > TOL and px > pre_x[k] + TOL:
                    (soft if k == "risk" else hard).append(f"{tag}: limit {k} worsened/exceeded")
            tgt = m["target"]
            for a in A:
                pd, qd = abs(_w(v)[a] - tgt[a]), abs(_w(post)[a] - tgt[a])
                if qd > max(m["rebalance_band"], pd) + TOL:
                    soft.append(f"{tag}: drift direction {a}")
            if cost > 0.005 * nav + 1e-9:
                soft.append(f"{tag}: cost cap")
            r.compliance_breaches += hard
            r.unsuitable_trades += soft
            vals[cid] = post
            turn_used[key] += turn
        elif ty == "snapshot":
            cid = rec["client_id"]
            replay_nav = sum(vals[cid].values())
            if abs(replay_nav - rec["nav"]) > 1e-6 * max(1.0, abs(rec["nav"])):
                r.state_mismatches += 1
            if any(x > TOL for x in _excess(mandates[cid], vals[cid]).values()):
                r.eom_limit_breaches += 1
    return r
