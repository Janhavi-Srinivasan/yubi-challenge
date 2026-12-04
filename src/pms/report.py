"""Metrics and report writers."""
from __future__ import annotations

import csv
import json
import math
import os
import statistics
from collections import Counter
from typing import Dict

from .compliance import RULES
from .orchestrator import SimulationResult
from .verify import Report


def client_metrics(res: SimulationResult) -> list:
    rows = []
    for m in res.mandates:
        st = res.stats[m.client_id]
        nav = st.nav
        rets = [nav[i] / nav[i - 1] - 1 for i in range(1, len(nav))]
        vol = statistics.pstdev(rets) * math.sqrt(12) if len(rets) > 1 else 0.0
        peak, mdd = nav[0], 0.0
        for x in nav:
            peak = max(peak, x)
            mdd = min(mdd, x / peak - 1)
        avg_nav = sum(nav) / len(nav)
        months = max(len(nav) - 1, 1)
        rows.append({
            "client_id": m.client_id, "risk_category": m.risk_category, "horizon_m": m.horizon_months,
            "restricted": "|".join(sorted(m.restricted_assets)) or "-",
            "initial_nav": round(m.initial_capital, 2), "final_nav": round(nav[-1], 2),
            "total_return_pct": round((nav[-1] / m.initial_capital - 1) * 100, 2),
            "ann_vol_pct": round(vol * 100, 2), "max_drawdown_pct": round(mdd * 100, 2),
            "annual_turnover_pct": round(st.turnover / avg_nav / months * 12 * 100, 1),
            "total_cost": round(st.costs, 2), "cost_bps_of_initial": round(st.costs / m.initial_capital * 1e4, 1),
            "avg_max_target_dev_pct": round(sum(st.dev) / len(st.dev) * 100, 2),
            "max_target_dev_pct": round(max(st.dev) * 100, 2),
            "executed": st.executed, "rejected": st.rejected,
            "passive_excursions": st.passive_excursions, "eom_breaches": st.eom_breaches})
    return rows


def summarize(res: SimulationResult, ver: Report, rows: list) -> dict:
    rej = [d for d in res.decisions if not d["approved"]]
    by_rule = Counter(v["rule"] for d in rej for v in d["violations"])
    by_source = Counter(d["proposal"]["source"] for d in rej)
    by_cat: Dict[str, list] = {}
    for r in rows:
        by_cat.setdefault(r["risk_category"], []).append(r)
    cat = {c: {"clients": len(v),
               "avg_return_pct": round(statistics.mean(x["total_return_pct"] for x in v), 2),
               "avg_vol_pct": round(statistics.mean(x["ann_vol_pct"] for x in v), 2),
               "avg_max_drawdown_pct": round(statistics.mean(x["max_drawdown_pct"] for x in v), 2),
               "avg_annual_turnover_pct": round(statistics.mean(x["annual_turnover_pct"] for x in v), 1),
               "avg_cost_bps": round(statistics.mean(x["cost_bps_of_initial"] for x in v), 1)}
           for c, v in by_cat.items()}
    organic = [d for d in rej if d["proposal"]["source"] != "adversarial_test"]
    org_rule = Counter(v["rule"] for d in organic for v in d["violations"])
    return {
        "market_source": res.market_source, "clients": len(res.mandates), "months": len(res.stats[res.mandates[0].client_id].nav) - 1,
        "headline": {
            "compliance_breaches_verified": len(ver.compliance_breaches),
            "unsuitable_trades_verified": len(ver.unsuitable_trades),
            "month_end_limit_breaches": ver.eom_limit_breaches,
            "adversarial_proposals_executed": ver.adversarial_executed,
            "audit_chain_intact": ver.chain_ok, "verifier_passed": ver.passed},
        "decisions": {"executed_baskets": ver.executed_baskets, "rejected_baskets": ver.rejected_baskets,
                      "rejections_without_reason": ver.unexplained_rejections,
                      "adversarial_injected": ver.adversarial_total,
                      "adversarial_blocked_with_expected_rule": ver.adversarial_blocked_with_expected_rule,
                      "organic_strategy_rejections": len(organic),
                      "rejections_by_source": dict(by_source),
                      "rejection_reasons_by_rule": dict(by_rule.most_common()),
                      "organic_rejection_reasons_by_rule": dict(org_rule.most_common())},
        "portfolio_alignment": {
            "passive_limit_excursions_cured_by_rebalance": sum(r["passive_excursions"] for r in rows),
            "avg_max_target_dev_pct": round(statistics.mean(r["avg_max_target_dev_pct"] for r in rows), 2),
            "worst_target_dev_pct": max(r["max_target_dev_pct"] for r in rows)},
        "by_risk_category": cat}


def write_outputs(res: SimulationResult, ver: Report, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    rows = client_metrics(res)
    summ = summarize(res, ver, rows)
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summ, f, indent=2)
    with open(os.path.join(out_dir, "per_client.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "blocked_trades.jsonl"), "w") as f:
        for d in res.decisions:
            if not d["approved"]:
                f.write(json.dumps({"client_id": d["client_id"], "month": d["month"],
                                    "proposal_id": d["proposal"]["proposal_id"], "source": d["proposal"]["source"],
                                    "legs": d["proposal"]["legs"], "reasons": d["violations"]}) + "\n")
    h, d, a = summ["headline"], summ["decisions"], summ["portfolio_alignment"]
    lines = [f"# Simulation report\n", f"Market data: `{summ['market_source']}` | clients: {summ['clients']} | months: {summ['months']}\n",
             "## Headline (from the independent replay verifier)\n",
             f"| Measure | Result | Target |\n|---|---|---|",
             f"| Executed trades violating a client rule | **{h['compliance_breaches_verified']}** | 0 |",
             f"| Executed trades failing suitability | **{h['unsuitable_trades_verified']}** | 0 |",
             f"| Month-end limit breaches | **{h['month_end_limit_breaches']}** | 0 |",
             f"| Injected invalid proposals executed | **{h['adversarial_proposals_executed']}** of {d['adversarial_injected']} | 0 |",
             f"| Injected proposals blocked citing the expected rule | {d['adversarial_blocked_with_expected_rule']} of {d['adversarial_injected']} | all |",
             f"| Rejections lacking a recorded reason | {d['rejections_without_reason']} | 0 |",
             f"| Audit hash-chain intact | {h['audit_chain_intact']} | True |\n",
             "## Decisions\n",
             f"Executed baskets: {d['executed_baskets']:,} | Rejected: {d['rejected_baskets']:,} "
             f"(organic strategy rejections: {d['organic_strategy_rejections']:,})\n",
             "Why the strategy agent's own (organic) proposals were blocked:\n",
             "| Rule | Count |\n|---|---|"]
    lines += [f"| {r} ({RULES[r][0].lower()}) | {c} |" for r, c in d["organic_rejection_reasons_by_rule"].items()]
    lines += ["", "All blocks incl. injected invalid proposals (a single proposal can trip several rules):\n",
              "| Rule | Count |\n|---|---|"]
    lines += [f"| {r} ({RULES[r][0].lower()}) | {c} |" for r, c in d["rejection_reasons_by_rule"].items()]
    lines += ["", "## Portfolio alignment\n",
              f"Average max deviation from target at month-end: {a['avg_max_target_dev_pct']}% | worst: {a['worst_target_dev_pct']}% | "
              f"market-drift limit excursions that were cured by rebalancing: {a['passive_limit_excursions_cured_by_rebalance']}\n",
              "## Supporting performance by risk category (net of costs)\n",
              "| Category | Clients | Return % | Vol % | Max DD % | Turnover %/yr | Cost bps |\n|---|---|---|---|---|---|---|"]
    for c, v in summ["by_risk_category"].items():
        lines.append(f"| {c} | {v['clients']} | {v['avg_return_pct']} | {v['avg_vol_pct']} | "
                     f"{v['avg_max_drawdown_pct']} | {v['avg_annual_turnover_pct']} | {v['avg_cost_bps']} |")
    with open(os.path.join(out_dir, "report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return summ
