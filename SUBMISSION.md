# SUBMISSION — Compliance-First Autonomous Portfolio Management System

*Prototype for 50 synthetic client accounts over a 24-month simulation. Simulated money; not investment advice.*

---

## 1. Problem definition

Managing many accounts means every portfolio decision must respect that client's own objectives and restrictions
(permitted/restricted assets, concentration, cash needs, risk appetite). Two failure modes follow:

1. **Rules scattered or checked inconsistently** → a strategy proposes a trade that is sensible in general but
   unsuitable or prohibited for *this* account.
2. **Manual review doesn't scale** with accounts × rebalancing events.

**Goal:** make portfolio decisions for 50 clients over 24 monthly steps while enforcing client-specific rules *before*
any trade executes, record why each trade was approved/blocked, and finish with **zero compliance breaches and zero
unsuitable trades**.

**Operational definitions used (so the target is measurable):**

| Term | Definition in this repo |
|---|---|
| Compliance breach | An *executed* basket that violates any hard rule (R*: permitted/restricted asset, no short, cash ≥ 0, concentration, equity cap, min liquidity, turnover) |
| Unsuitable trade | An *executed* basket that violates any suitability rule (S*: risk budget, horizon fit, drift direction, cost cap, min size) |
| Month-end breach (extra) | Any client limit exceeded in a month-end snapshot, trade or no trade |

---

## 2. Approach

**Separate deciding from approving.** The strategy component has no authority; the compliance checker has final
authority and strategy output can't bypass it (tests assert this for every proposal kind and source).

**Components** (all in `src/pms/`):

| Spec component | Module | Notes |
|---|---|---|
| Client profile manager | `clients.py` | 50 deterministic mandates: 5 risk categories × 10, differing horizon (12–240m), min liquidity (2–15%), restricted assets (0–2 each), concentration/equity/risk limits |
| Portfolio strategy agent | `strategy.py` | Rebalance basket to the client's own target + a **deliberately account-unaware momentum overlay** |
| Compliance checker | `compliance.py` | 14 rules, atomic baskets, collects *all* violations, cure semantics |
| Trade simulator | `execution.py` | Per-asset bps costs; checker simulates with the *same function* the executor uses |
| Monitoring & audit log | `audit.py`, `orchestrator.py` | SHA-256 hash-chained JSONL with enough inputs to reconstruct each decision |
| (added) Independent verifier | `verify.py` | Replays the log with separate arithmetic and separate rule code |

**Design decisions worth defending**

* **Why make the strategy account-unaware?** If the strategy only ever proposed clean trades, a zero-breach result
  would be vacuous. The momentum overlay picks from the whole universe, so it routinely tries to buy assets a client
  can't hold (170 restricted + 239 non-permitted buy attempts, plus 17 horizon violations, blocked organically in the
  default run).
* **Atomic baskets.** A tilt is "sell X, buy Y". Judging legs alone would reject the sell (drift) before the buy could
  fund it. Baskets are evaluated on their net post-trade state; rebalances fall back to leg-by-leg if rejected.
* **Cure semantics.** Markets can push an account over a limit *without any trade*. Blocking everything in that state
  would freeze the account, so a trade is allowed iff it doesn't worsen the excess. Those market-driven excursions are
  counted and logged separately (`passive_excursion`), not hidden.
* **Costs are inside the check.** A trade sitting exactly on a limit is blocked, because costs shrink NAV and push the
  weight fractionally over (found while writing tests; now pinned by `test_boundary_*`).
* **Margins by construction.** Hard limits sit 8pp from the strategic target while the strategy rebalances at 3pp drift
  or when within 1pp of a limit, so ordinary months never approach a breach.
* **Stdlib-only, deterministic.** No numpy, no network, no randomness except seeded `random.Random`; two runs produce
  byte-identical audit logs (tested).

---

## 3. Data and simulation

* **Clients:** 50 synthetic mandates (`generate_clients(50, seed=2024)`); each target is validated to satisfy every
  limit with margin (tested at 3 headroom levels).
* **Universe (7):** cash proxy, government securities, corporate bonds, gold, large/mid/small-cap equity.
* **Market data used for the reported results: SYNTHETIC.** The build sandbox had no access to public data sources, so
  the reported run uses a seeded 36-month factor-model series (12 warm-up months for momentum + 24 simulated) with a
  3-month equity crisis (equity shock, bond/gold flight-to-quality). **This is not historical data.** The loader
  `--data file.csv` (returns or NAV levels) is implemented and tested; `data/README.md` lists suggested public proxies.
  Absolute returns in the report (~15–19% over two years) are an artefact of the synthetic drift assumptions and should
  not be read as performance evidence.
* **Step:** month 0 onboarding (100% cash → target), then 24 monthly steps: mark-to-market → review → propose → gate →
  execute → audit. Transaction costs 10–40 bps by asset, paid from cash.

---

## 4. Results (default run: `pms run`, seed 7, `results/`)

| Success measure | Result | Target |
|---|---|---|
| Executed trades violating a client rule (verifier) | **0** | 0 |
| Executed trades failing suitability (verifier) | **0** | 0 |
| Month-end limit breaches | **0** | 0 |
| Blocked trades with a recorded reason | 1,955 / 1,955 | all |
| Injected invalid proposals executed | **0 of 1,200** | 0 |
| …blocked citing the rule they were built to violate | 1,200 / 1,200 | all |
| Audit hash chain intact | yes | yes |
| Alignment: avg / worst max-deviation from target at month-end | 1.68% / 3.00% (the band) | within band |

* **Volume:** 495 executed baskets, 1,955 rejected (1,200 injected + 755 organic strategy rejections).
* **Organic rejections** (strategy's own proposals): 861 rule hits for DRIFT_DIRECTION, 239 PERMITTED_ASSET,
  170 RESTRICTED_ASSET, 17 HORIZON_FIT (one proposal can trip several rules).
* **Supporting performance** (net of costs, per category) is in `results/report.md` and `per_client.csv`: volatility
  rises monotonically with risk category (3.8% → 15.0%), max drawdown −2.1% → −20.7%, annual turnover ≈ 26–37%, cost
  14–31 bps of initial capital over two years.

**Robustness (`pms sweep`, reproducible).** 20 market seeds × 3 limit tightnesses × 50 clients × 24 months = 60 full
runs, each independently verified:

| Headroom (target→limit) | Failed runs | Market-driven limit excursions, all cured |
|---|---|---|
| 8pp (default) | 0 / 20 | 1 |
| 4pp | 0 / 20 | 329 |
| 3pp | 0 / 20 | 753 |

**Important honesty note:** in the *default* configuration the market almost never pushes an account past a hard limit
(0 excursions on the reported seed). The tighter-limit runs exist precisely to prove the cure path works when it
*is* needed.

---

## 5. Testing (75 tests, ~5 s)

* **Unit / edge:** one test per rule; boundaries; NaN/∞/negative/zero notionals; CASH not tradable; unknown asset;
  wrong client; empty basket; zero NAV; all-violations-reported; atomicity; gate purity; cure allowed vs worsening
  blocked; costs counted in cash sufficiency.
* **Invariants / property:** a fuzzer pushes ~6,000 random proposals (50 mandates, random holdings/turnover) through the
  gate and asserts, for every approved one: no negative holdings or cash, NAV falls by exactly the cost, buys only in
  permitted/unrestricted assets, no limit worsened, turnover within cap. Full-run invariants: cash ≥ 0, weights sum to
  1, zero month-end excess, determinism, 8 market seeds, tight-limit runs with cures exercised.
* **Audit integrity:** tampering, deletion, reordering all break the chain; a **forged log re-signed with a valid
  chain** (a restricted-asset buy marked "approved") is still caught by the verifier's replay.
* **Mutation check (run during development):** 7 deliberately broken versions of the gate (skip restricted check,
  ignore concentration, drop costs from cash, loosen cure, disable turnover cap, allow shorting, truncate violations)
  were each caught by the suite.

---

## 6. Limitations (read before trusting the headline)

1. **Synthetic market data** in the reported results (see §3). Real data may behave differently, though the rule
   enforcement does not depend on the data source.
2. **The rules are ones I defined.** Zero breaches means those rules were enforced; it does not mean they're the right
   rules. The 14-rule set is a stand-in for a real suitability/compliance policy.
3. **The verifier is independent code, not an independent specification.** It re-implements the rules separately, so it
   catches implementation bugs, tampering and executor/log drift, but a misreading of the *policy* would appear in both.
4. **"Agents" are deterministic components**, not LLM agents; chosen so the safety layer can be exhaustively tested.
   An LLM-based strategy could be dropped in behind `StrategyAgent.propose` unchanged because it has no authority.
5. **Simplifications:** monthly steps only; flat bps costs, no market impact; no taxes, cash flows, settlement lag,
   price staleness, or intramonth breaches; risk score is a no-diversification upper bound, not a covariance model.
6. **Docker image not built in the authoring sandbox** (no Docker there). The same install + test + run path was
   verified in a clean virtualenv via `pip install ".[dev]"`; the Dockerfile runs the test-suite at build time.
7. **A real zero-breach claim would need** broader data, operational controls, legal review and human oversight.

---

## 7. Reproduce

```bash
pip install -e ".[dev]" && pytest -q && pms run --out results && pms sweep
```