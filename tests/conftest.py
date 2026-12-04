import pytest

from pms.compliance import MonthContext
from pms.config import ASSETS
from pms.models import Mandate, Proposal, Trade


def make_mandate(**over):
    base = dict(
        client_id="T001", risk_category="BALANCED", horizon_months=60, min_cash_pct=0.05,
        permitted_assets=frozenset({"CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID"}),
        restricted_assets=frozenset({"EQ_SMALL"}), max_single_asset_pct=0.45, max_equity_pct=0.55,
        max_risk_score=0.14, max_monthly_turnover=0.35, rebalance_band=0.03, initial_capital=1_000_000.0,
        target={"CASH": .09, "GSEC": .20, "CORP": .20, "GOLD": .08, "EQ_LARGE": .33, "EQ_MID": .10, "EQ_SMALL": 0.0})
    base.update(over)
    return Mandate(**base)


def holdings(m=None, nav=1_000_000.0):
    m = m or make_mandate()
    return {a: m.target.get(a, 0.0) * nav for a in ASSETS}


def prop(*legs, client="T001", kind="TACTICAL", source="strategy"):
    return Proposal("P", client, kind, source, tuple(Trade(*l) for l in legs))


def ctx(month=3, nav=1_000_000.0, used=0.0):
    return MonthContext(month, nav, used)


@pytest.fixture
def mandate():
    return make_mandate()


@pytest.fixture
def vals(mandate):
    return holdings(mandate)
