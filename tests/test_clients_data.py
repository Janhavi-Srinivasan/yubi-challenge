import csv

import pytest

from pms.clients import CATEGORIES, generate_clients
from pms.compliance import limit_excess
from pms.config import ASSETS, EQUITY, MIN_HORIZON_TO_BUY
from pms.data import load_csv, synthetic


def test_fifty_distinct_deterministic_clients():
    a, b = generate_clients(50, 2024), generate_clients(50, 2024)
    assert len(a) == 50 and len({m.client_id for m in a}) == 50
    assert [m.fingerprint() for m in a] == [m.fingerprint() for m in b]
    assert len({m.fingerprint() for m in a}) == 50
    assert {m.risk_category for m in a} == set(CATEGORIES)


@pytest.mark.parametrize("headroom", [0.08, 0.04, 0.03])
def test_every_mandate_is_internally_consistent(headroom):
    for m in generate_clients(50, 2024, headroom):
        assert sum(m.target.values()) == pytest.approx(1.0, abs=1e-6)
        assert not (m.permitted_assets & m.restricted_assets)
        assert all(m.target[a] == 0 for a in ASSETS if a not in m.permitted_assets)
        assert "CASH" in m.permitted_assets and "GSEC" in m.permitted_assets
        assert m.target["CASH"] >= m.min_cash_pct + 0.039
        for a, need in MIN_HORIZON_TO_BUY.items():
            if m.horizon_months < need:
                assert a not in m.permitted_assets
        # the strategic target itself must satisfy every limit with margin
        ex = limit_excess(m, {a: m.target[a] * 1e6 for a in ASSETS})
        assert all(x < 0 for x in ex.values()), (m.client_id, ex)


def test_restrictions_vary_across_clients():
    ms = generate_clients(50, 2024)
    assert len({m.restricted_assets for m in ms}) > 3
    assert any(not m.restricted_assets for m in ms) and any(len(m.restricted_assets) == 2 for m in ms)


def test_synthetic_data_deterministic_and_has_crisis():
    a, b = synthetic(24, seed=7), synthetic(24, seed=7)
    assert a.returns == b.returns and a.fingerprint() == b.fingerprint()
    assert a.sim_months == 24 and len(a.returns) == 36
    worst = min(r["EQ_LARGE"] for r in a.returns)
    assert worst < -0.03
    assert synthetic(24, seed=8).fingerprint() != a.fingerprint()
    assert all(r[x] > -1 for r in a.returns for x in ASSETS)


def test_momentum_uses_only_past_rows():
    md = synthetic(24, seed=3)
    assert md.momentum(1)["EQ_LARGE"] == pytest.approx(
        __import__("math").prod(1 + r["EQ_LARGE"] for r in md.returns[md.warmup - 5: md.warmup + 1]) - 1)


def _write(tmp_path, rows):
    p = tmp_path / "m.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["date", *ASSETS]); w.writerows(rows)
    return str(p)


def test_csv_loader_returns_and_nav(tmp_path):
    rows = [[f"2020-{i:02d}", *[0.01] * len(ASSETS)] for i in range(1, 37)]
    md = load_csv(_write(tmp_path, rows), "returns", 24)
    assert md.sim_months == 24 and md.returns[0]["GSEC"] == 0.01
    nav = [[f"d{i}", *[100 * 1.01 ** i] * len(ASSETS)] for i in range(0, 37)]
    md2 = load_csv(_write(tmp_path, nav), "nav", 24)
    assert md2.returns[-1]["EQ_MID"] == pytest.approx(0.01)


def test_csv_loader_rejects_missing_column_and_short_history(tmp_path):
    p = tmp_path / "bad.csv"; p.write_text("date,CASH\n2020-01,0.01\n")
    with pytest.raises(ValueError):
        load_csv(str(p))
    with pytest.raises(ValueError):
        load_csv(_write(tmp_path, [["d", *[0.0] * len(ASSETS)]] * 5), "returns", 24)
