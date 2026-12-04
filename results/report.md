# Simulation report

Market data: `synthetic(seed=7,crisis=True)` | clients: 50 | months: 24

## Headline (from the independent replay verifier)

| Measure | Result | Target |
|---|---|---|
| Executed trades violating a client rule | **0** | 0 |
| Executed trades failing suitability | **0** | 0 |
| Month-end limit breaches | **0** | 0 |
| Injected invalid proposals executed | **0** of 1200 | 0 |
| Injected proposals blocked citing the expected rule | 1200 of 1200 | all |
| Rejections lacking a recorded reason | 0 | 0 |
| Audit hash-chain intact | True | True |

## Decisions

Executed baskets: 495 | Rejected: 1,955 (organic strategy rejections: 755)

Why the strategy agent's own (organic) proposals were blocked:

| Rule | Count |
|---|---|
| DRIFT_DIRECTION (suitability) | 861 |
| PERMITTED_ASSET (compliance) | 239 |
| RESTRICTED_ASSET (compliance) | 170 |
| HORIZON_FIT (suitability) | 17 |

All blocks incl. injected invalid proposals (a single proposal can trip several rules):

| Rule | Count |
|---|---|
| DRIFT_DIRECTION (suitability) | 2679 |
| MIN_LIQUIDITY (compliance) | 716 |
| PERMITTED_ASSET (compliance) | 523 |
| CASH_SUFFICIENT (compliance) | 468 |
| SINGLE_ASSET_LIMIT (compliance) | 412 |
| RESTRICTED_ASSET (compliance) | 282 |
| EQUITY_LIMIT (compliance) | 217 |
| NO_SHORT (compliance) | 200 |
| HORIZON_FIT (suitability) | 57 |
| TURNOVER_LIMIT (compliance) | 33 |
| RISK_BUDGET (suitability) | 1 |

## Portfolio alignment

Average max deviation from target at month-end: 1.68% | worst: 3.0% | market-drift limit excursions that were cured by rebalancing: 0

## Supporting performance by risk category (net of costs)

| Category | Clients | Return % | Vol % | Max DD % | Turnover %/yr | Cost bps |
|---|---|---|---|---|---|---|
| CONSERVATIVE | 10 | 18.25 | 3.76 | -2.1 | 25.8 | 13.8 |
| MODERATE_CONSERVATIVE | 10 | 18.93 | 5.19 | -4.83 | 31.7 | 19.7 |
| BALANCED | 10 | 19.13 | 7.63 | -8.82 | 36.8 | 24.6 |
| GROWTH | 10 | 18.92 | 11.42 | -14.68 | 35.8 | 29.6 |
| AGGRESSIVE | 10 | 14.52 | 14.96 | -20.68 | 32.2 | 30.6 |
