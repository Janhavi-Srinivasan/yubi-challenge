# Compliance-First Portfolio Management (50 clients, 24 months)

A prototype that manages simulated portfolios for 50 synthetic clients over 24 months. A strategy proposes trades,
and a separate compliance checker approves or blocks each one against that client's own rules before anything is
executed. Every decision is saved in an audit log, and a second program re-checks that log.

> Synthetic clients, simulated money, not investment advice.

> **Data note:** the client profiles and, by default, the market prices are synthetic, so the reported returns are
> illustrative only. Real NAV data can be loaded with `--data` (see `data/README.md`).

## How it works

Each month, for each client:

1. Load the client's rules and current holdings.
2. Update asset values using that month's market data.
3. The strategy proposes trades (rebalance to the target mix, plus a small momentum tilt).
4. The compliance checker tests each proposal against the client's rules.
5. Approved trades are applied by the trade simulator, including transaction costs.
6. Rejected trades are not executed, and the reasons are recorded.
7. Holdings, decisions and reasons are written to the audit log.

The checker has the final say. The strategy cannot override a client restriction.

## Rules checked

- Buy only permitted assets, never restricted ones
- No selling more than is held; cash cannot go negative
- Limits on any single asset and on total equity
- Minimum cash share
- Monthly turnover limit
- Risk limit and horizon fit
- A trade must not move a holding further from its target
- Cost cap and minimum trade size

If market moves push an account over a limit, a trade is allowed only if it does not make the excess worse.

## Run

Requires Python 3.10 or newer. Running the simulation needs no third-party packages; `pytest` is needed for the tests.

```bash
pip install -e ".[dev]"
python -m pytest -q                               # 75 tests
python -m pms run --out results                   # run the simulation and write reports
python -m pms verify --audit results/audit.jsonl  # re-check an audit log independently
```

If you do not install the package, set the path first: `export PYTHONPATH=src` (Git Bash, Linux, macOS).

Optional:

```bash
python -m pms run --data data/market.csv --data-kind nav   # use real NAV data (see data/README.md)
python -m pms run --headroom 0.035 --out /tmp/tight        # tighter limits, exercises the drift-repair path
python -m pms sweep                                        # many market paths, each independently verified
```

Docker (the build runs the tests; the container runs the simulation with the default synthetic data):

```bash
docker build -t pms .
docker run --rm -v "$PWD/results:/app/results" pms
```

## Repository layout

```
README.md  SUBMISSION.md  Dockerfile  pyproject.toml
src/pms/   clients.py      creates the 50 client profiles
           strategy.py     proposes trades
           compliance.py   checks each trade against the client's rules
           execution.py    applies approved trades with costs
           orchestrator.py runs the monthly loop
           audit.py        writes the hash-chained audit log
           verify.py       re-checks the audit log with separate code
           adversarial.py  injects deliberately invalid trades to test the checker
           data.py         market data (synthetic generator or CSV loader)
           report.py, cli.py, config.py, models.py
tests/     unit, edge-case and invariant tests
data/      README.md and mf_data.py (builds a real-data CSV from AMFI NAVs via mfapi.in)
results/   output of the reported run
```

## Outputs (`results/`)

- `report.md`: summary of the run
- `summary.json`: the same numbers, machine-readable
- `per_client.csv`: one row per client
- `blocked_trades.jsonl`: every rejected trade with its reasons
- `audit.jsonl`: full decision log; edits to it are detectable

## Limits of the result

Zero breaches means the rules defined here were enforced in this simulation. It does not show that a live system
would be breach-free, and the reported returns come from synthetic prices. See `SUBMISSION.md` for details.
