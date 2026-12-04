# Compliance-First Autonomous Portfolio Management (50 clients × 24 months)

A research prototype that manages **simulated** portfolios for **50 synthetic clients** over a **two-year monthly
simulation**, with one organising principle: *the strategy proposes, the compliance checker disposes.* Every proposed
trade is checked against that client's own mandate before it can execute, and every decision is written to a
tamper-evident audit log that an **independent verifier** replays from scratch.

> Synthetic clients, simulated money, not investment advice. See "What the result does and does not show" below.

## Architectural execution flow

```
 each monthly step t = 0..24, for each of the 50 clients
 ─────────────────────────────────────────────────────────────────────────────────────────────
  Client Profile Manager ──► Mandate (permitted/restricted assets, concentration, equity cap,
  (clients.py)                min liquidity, risk budget, turnover cap, horizon, target, band)
          │
  Market data (data.py) ──► mark holdings to market (t>0)  ──► log passive limit excursions
          │
          ▼
  Portfolio Strategy Agent (strategy.py)
     ├─ rebalance basket: back to target if drift > band / limit within 1pp / onboarding
     └─ tactical overlay: momentum tilt chosen from the WHOLE universe (account-unaware on purpose)
          │  proposals (atomic baskets)            ┌── adversarial.py injects invalid proposals
          ▼                                        │   (restricted buy, concentration, short sale,
  ┌───────────────────────────────┐◄───────────────┘    overspend, liquidity breach, non-permitted)
  │ Compliance Checker            │  FINAL AUTHORITY. Hard rules R* + suitability rules S*,
  │ (compliance.py)               │  ALL violations collected, atomic basket, cure semantics.
  └──────────────┬────────────────┘
       approved  │  rejected → recorded with every rule that fired (+ per-leg fallback for rebalances)
                 ▼
  Trade Simulator (execution.py) ── costs in bps, same function the checker simulates with
                 │
                 ▼
  Audit log (audit.py) ── SHA-256 hash-chained JSONL: mandate hash, pre-trade holdings, legs,
                          rules evaluated, outcome, reasons, post-trade holdings, month-end snapshot
 ─────────────────────────────────────────────────────────────────────────────────────────────
  verify.py: reads ONLY the log, replays every account with its own arithmetic and its own rule
  code, and counts breaches / unsuitable trades / unexplained rejections / state mismatches.
```

## Run

```bash
# local (Python ≥ 3.10, zero runtime dependencies)
pip install -e ".[dev]"
pytest -q                                   # 75 tests: unit, edge-case, invariant/fuzz, forged-log
pms run --out results                       # simulate + verify + write reports   (exit code 1 on any breach)
pms verify --audit results/audit.jsonl      # independently re-verify any audit log

# stress variants
pms run --headroom 0.035 --out /tmp/tight   # limits only 3.5pp from target → market drift breaches limits, cure path used
pms sweep                                   # 20 market seeds x 3 limit tightnesses, each independently verified
pms run --no-tactical --no-adversarial      # strategy rebalance only
pms run --data data/market.csv              # real monthly returns/NAVs (see data/README.md)

# docker (build runs the test-suite; container runs the simulation)
docker build -t pms . && docker run --rm -v "$PWD/results:/app/results" pms
```

(Without installing: `PYTHONPATH=src python -m pms run`.)

## Repository layout

```
README.md  SUBMISSION.md  Dockerfile  pyproject.toml
src/pms/   config · models · clients · data · strategy · compliance · execution · adversarial
           orchestrator · audit · verify · report · cli
tests/     test_compliance · test_execution · test_clients_data · test_strategy
           test_audit_verify · test_invariants
results/   output of the default run: report.md, summary.json, per_client.csv,
           blocked_trades.jsonl, audit.jsonl
```

## The rules (`compliance.py::RULES`)

| Rule | Kind | Meaning |
|---|---|---|
| PERMITTED_ASSET / RESTRICTED_ASSET | hard | buys only in permitted assets, never in restricted ones |
| NO_SHORT / CASH_SUFFICIENT | hard | cannot oversell; cash incl. costs can't go negative |
| SINGLE_ASSET_LIMIT / EQUITY_LIMIT | hard | post-trade concentration and equity caps |
| MIN_LIQUIDITY | hard | post-trade cash weight ≥ client minimum |
| TURNOVER_LIMIT | hard | monthly one-way turnover ≤ client cap (onboarding exempt) |
| RISK_BUDGET | suitability | post-trade risk score (Σ wᵢ·volᵢ) ≤ client budget |
| HORIZON_FIT | suitability | no buying assets that need a longer horizon than the client has |
| DRIFT_DIRECTION | suitability | trade may not push any asset further outside its rebalance band |
| COST_CAP / MIN_TRADE_SIZE | suitability | basket cost ≤ 50 bps NAV; no leg < 0.1% NAV (churn) |

**Cure semantics:** if market movement has already pushed an account over a limit, a trade is allowed only if it does
not *worsen* that excess. Without this a drifted account could never be repaired. Everything else is evaluated on the
post-trade state.

## Outputs

`report.md` (headline table, why trades were blocked, alignment, performance by category) · `summary.json` ·
`per_client.csv` (return, vol, drawdown, turnover, cost, deviation per client) · `blocked_trades.jsonl` (every rejection
with reasons) · `audit.jsonl` (full hash-chained decision trail).

## What the result does and does not show

Zero breaches means *the stated rules were enforced in this simulation*, by a gate whose behaviour is pinned by tests,
fuzzing and a separate replay verifier. It does not prove a live system would be breach-free. The "agents" are
deterministic components, not LLMs, which is a deliberate choice: the safety layer should be exhaustively testable.
Full discussion in `SUBMISSION.md`.