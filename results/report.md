# Simulation report

Market data: `csv:data/market.csv` | clients: 50 | months: 24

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

Executed baskets: 482 | Rejected: 1,968 (organic strategy rejections: 768)

Why the strategy agent's own (organic) proposals were blocked:

| Rule | Count |
|---|---|
| DRIFT_DIRECTION (suitability) | 828 |
| PERMITTED_ASSET (compliance) | 271 |
| RESTRICTED_ASSET (compliance) | 152 |
| HORIZON_FIT (suitability) | 28 |

All blocks incl. injected invalid proposals (a single proposal can trip several rules):

| Rule | Count |
|---|---|
| DRIFT_DIRECTION (suitability) | 2661 |
| MIN_LIQUIDITY (compliance) | 716 |
| PERMITTED_ASSET (compliance) | 555 |
| CASH_SUFFICIENT (compliance) | 467 |
| SINGLE_ASSET_LIMIT (compliance) | 408 |
| RESTRICTED_ASSET (compliance) | 264 |
| EQUITY_LIMIT (compliance) | 220 |
| NO_SHORT (compliance) | 200 |
| HORIZON_FIT (suitability) | 68 |
| TURNOVER_LIMIT (compliance) | 31 |

## Portfolio alignment

Average max deviation from target at month-end: 1.58% | worst: 3.0% | market-drift limit excursions that were cured by rebalancing: 0

## Supporting performance by risk category (net of costs)

| Category | Clients | Return % | Vol % | Max DD % | Turnover %/yr | Cost bps |
|---|---|---|---|---|---|---|
| CONSERVATIVE | 10 | 14.33 | 3.74 | -2.47 | 28.8 | 15.9 |
| MODERATE_CONSERVATIVE | 10 | 15.96 | 5.39 | -3.89 | 30.9 | 19.5 |
| BALANCED | 10 | 15.86 | 7.8 | -5.72 | 30.6 | 20.1 |
| GROWTH | 10 | 16.25 | 11.08 | -7.69 | 34.7 | 29.5 |
| AGGRESSIVE | 10 | 14.95 | 14.24 | -10.32 | 39.7 | 37.6 |
