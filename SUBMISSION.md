# SUBMISSION — Autonomous Portfolio Management System

*Prototype for 50 synthetic client accounts over a 24-month simulation. Simulated money; not investment advice.*

---

**Problem Number & Title:** [5] — Autonomous Portfolio Management System
**Candidate Name:** S Janhavi
**Institution & Roll Identifier:** Vellore Institute of Technology,Chennai [23BCE1321] 
**GitHub Repository Link:** https://github.com/Janhavi-Srinivasan/yubi-challenge
**Target Commit Hash:** [7–40 char SHA]



## 1. Problem Definition

Each of 50 clients has their own mandate: permitted and restricted assets, concentration, liquidity, risk and turnover limits. A strategy that ignores these can propose a trade forbidden for one account; manual review does not scale. Goal: simulate 50 accounts for 24 months, check every trade against its client's rules *before* execution, log the reason, and execute zero rule-breaking (*breach*) or unsuitable trades.

## 2. Solution Approach

Each month:
1. Client rules and holdings are loaded; prices update holdings.
2. The strategy proposes trades (rebalance to target, plus a momentum tilt).
3. The compliance checker approves or blocks each, with reasons.
4. Approved trades execute with costs; blocked ones do not.
5. Everything is logged, and a second program re-checks the log.

**Trade-offs**
- The tilt deliberately ignores client restrictions; otherwise zero breaches proves nothing.
- Baskets are all-or-nothing, so "sell A, buy B" is judged on its net result.
- If markets already push an account over a limit, a trade is allowed if it does not worsen the excess; otherwise the account could never be repaired.

## 3. User Interface

No GUI. Command line: `python -m pms run | verify | sweep`. Outputs are files in `results/`.

## 4. System Architecture & Technical Approach

Weight w_i = V_i / ΣV. Risk score r = Σ w_i σ_i (a no-diversification upper bound). A buy of n debits n(1+c_i); a sell credits n(1−c_i). Turnover = (buys+sells)/2 over month-start NAV. An approved trade must leave each limit's excess ≤ max(0, excess before). Plain dicts over 7 assets and frozen dataclasses make a check O(legs). Checker and executor share one arithmetic function. The audit log is a SHA-256 hash chain in JSONL. Standard library only, seeded RNG. No ML: deterministic rules are exhaustively testable.

## 5. Invariants, Concurrency & Edge Conditions

**Invariants:** cash and holdings never negative; no short selling; NAV falls only by costs; no approved trade worsens a limit; turnover within cap; zero month-end excess; baskets atomic; hash chain verifies. Single-threaded; clients are independent.

**Tested edge cases:** NaN, infinite, zero and negative sizes; empty basket; wrong client; CASH leg; weight exactly at a limit; 6,000 fuzzed proposals; 1,200 injected invalid trades; tampered, deleted and reordered logs; a forged log with valid hashes; 8 market seeds; tight limits.

## 6. Empirical Benchmarks & Performance Metrics

**Environment:** Linux container, 1 CPU, Python 3.12.3. **Data is synthetic, not historical:** seeded series, assumed returns 5–15%/yr, volatilities 0.5–25%, a 3-month equity crash, costs 10–40 bps. No baseline compared.

| Measure | Result |
|---|---|
| Executed breaches / unsuitable trades | 0 / 0 |
| Injected invalid trades executed | 0 of 1,200 |
| 50 clients × 24 months | 2,450 decisions, 0.44 s run, 0.16 s verify |
| Gate latency | p50 29 µs, p99 72 µs (~34k checks/s) |
| 2-year volatility by risk category | 3.8% to 15.0% |
| Max drawdown by risk category | −2.1% to −20.7% |

Returns (14–19%) reflect assumed drifts, not performance evidence.

## 7. Trade-Off Analysis & Scalability Limits

**Trade-offs:** the independent verifier adds code and runtime; JSONL is readable but large (~40 KB per client-year); monthly steps miss intramonth breaches.

**At 10×:** 500 clients ran in 4.5 s (verify 2.4 s, 40 MB log, passed); scaling is linear. Bottlenecks: one audit file and hash chain (serial writes), and a verifier that holds the whole log. Remediation: shard clients across processes, one chain per shard under a periodic root hash, batched writes, a streaming verifier.

## 8. AI Assistance Audit Log

**Tools:** Claude Sonnet 5.5 (Anthropic, claude.ai with code execution) wrote most of the code, tests and this document. I defined the task, ran everything locally and reviewed the results.

**Flawed output, diagnosis, fix**
1. *Wrong test assumption.* The AI wrote a test expecting a trade ending exactly on a concentration limit to pass. It failed. Diagnosis: transaction costs shrink NAV, so the asset's weight ends fractionally above the limit; the gate was right. Fix: test either side of the boundary.
2. *Untested repair path.* The first run had zero limit excursions, so the "cure" logic never executed despite passing tests. Fix: `--headroom` stress runs, 753 excursions repaired, 0 breaches.
3. *Bad data assumptions.* The AI's placeholder fund code was a real fund, so seven downloaded series were identical (same 19,093-byte size), and several suggested funds were discontinued (data ending 2013, 2019, 2022). Fix: duplicate-code and staleness guards; incomplete months dropped.
