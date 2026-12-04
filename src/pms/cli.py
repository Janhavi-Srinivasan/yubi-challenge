from __future__ import annotations

import argparse
import json
import os
import sys

from .audit import AuditLog
from .clients import generate_clients
from .data import load_csv, synthetic
from .orchestrator import Simulation
from .report import write_outputs
from .strategy import StrategyAgent
from .verify import verify_file


def run(args) -> int:
    market = (load_csv(args.data, args.data_kind, args.months) if args.data
              else synthetic(args.months, seed=args.market_seed, crisis=not args.no_crisis))
    mandates = generate_clients(args.clients, args.client_seed, args.headroom)
    os.makedirs(args.out, exist_ok=True)
    audit_path = os.path.join(args.out, "audit.jsonl")
    sim = Simulation(mandates, market, args.months, StrategyAgent(tactical=not args.no_tactical),
                     AuditLog(audit_path), adversarial_tests=not args.no_adversarial)
    res = sim.run()
    ver = verify_file(audit_path)
    summ = write_outputs(res, ver, args.out)
    print(json.dumps(summ["headline"], indent=2))
    print(f"outputs written to {args.out}/ (report.md, summary.json, per_client.csv, blocked_trades.jsonl, audit.jsonl)")
    return 0 if ver.passed else 1


def verify(args) -> int:
    r = verify_file(args.audit)
    print(json.dumps({"passed": r.passed, "chain": r.chain_msg, "executed": r.executed_baskets,
                      "rejected": r.rejected_baskets, "compliance_breaches": len(r.compliance_breaches),
                      "unsuitable_trades": len(r.unsuitable_trades), "state_mismatches": r.state_mismatches,
                      "eom_limit_breaches": r.eom_limit_breaches,
                      "adversarial_executed": r.adversarial_executed}, indent=2))
    return 0 if r.passed else 1


def sweep(args) -> int:
    """Robustness sweep: many market paths x several limit tightnesses, each independently verified."""
    import tempfile
    rows, failed = [], 0
    for hr in args.headroom:
        bad = exc = 0
        for seed in range(args.seeds):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "audit.jsonl")
                res = Simulation(generate_clients(args.clients, args.client_seed, hr),
                                 synthetic(args.months, seed=seed), args.months, audit=AuditLog(path)).run()
                ok = verify_file(path).passed
                bad += (not ok)
                exc += sum(s.passive_excursions for s in res.stats.values())
        failed += bad
        rows.append({"headroom": hr, "runs": args.seeds, "failed_runs": bad, "limit_excursions_cured": exc})
    print(json.dumps(rows, indent=2))
    return 0 if failed == 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pms", description="Compliance-first portfolio management prototype")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the simulation, verify it, write reports")
    r.add_argument("--clients", type=int, default=50)
    r.add_argument("--months", type=int, default=24)
    r.add_argument("--client-seed", type=int, default=2024)
    r.add_argument("--market-seed", type=int, default=7)
    r.add_argument("--data", help="CSV of monthly returns/NAVs (see README); default: synthetic")
    r.add_argument("--data-kind", choices=["returns", "nav"], default="returns")
    r.add_argument("--headroom", type=float, default=0.08, help="target-to-hard-limit distance; lower = harsher")
    r.add_argument("--out", default="results")
    r.add_argument("--no-crisis", action="store_true")
    r.add_argument("--no-tactical", action="store_true")
    r.add_argument("--no-adversarial", action="store_true")
    r.set_defaults(fn=run)
    v = sub.add_parser("verify", help="independently replay an audit log")
    v.add_argument("--audit", required=True)
    v.set_defaults(fn=verify)
    w = sub.add_parser("sweep", help="many market seeds x limit tightnesses, each independently verified")
    w.add_argument("--seeds", type=int, default=20)
    w.add_argument("--headroom", type=float, nargs="+", default=[0.08, 0.04, 0.03])
    w.add_argument("--clients", type=int, default=50)
    w.add_argument("--months", type=int, default=24)
    w.add_argument("--client-seed", type=int, default=2024)
    w.set_defaults(fn=sweep)
    a = ap.parse_args(argv)
    return a.fn(a)
