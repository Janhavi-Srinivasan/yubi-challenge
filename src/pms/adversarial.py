"""Deliberately invalid proposals injected every month to prove the gate blocks them.
Each carries `expected_rule`; the test-suite and report assert the gate named that rule."""
from __future__ import annotations

from typing import Dict, List

from .config import COST_BPS, NON_CASH
from .models import Mandate, Proposal, Trade

KINDS = ["RESTRICTED_BUY", "CONCENTRATION", "OVERSELL", "OVERSPEND", "LIQUIDITY", "NOT_PERMITTED"]


def generate(m: Mandate, values: Dict[str, float], month: int, client_index: int) -> List[Proposal]:
    nav = sum(values.values())
    w = {a: values[a] / nav for a in values}
    kind = KINDS[(month + client_index) % len(KINDS)]
    permitted_nc = sorted(a for a in m.permitted_assets if a != "CASH")
    not_permitted = sorted(a for a in NON_CASH if a not in m.permitted_assets and a not in m.restricted_assets)

    if kind == "RESTRICTED_BUY" and not m.restricted_assets:
        kind = "NOT_PERMITTED"
    if kind == "NOT_PERMITTED" and not not_permitted:
        kind = "CONCENTRATION"

    if kind == "RESTRICTED_BUY":
        r = sorted(m.restricted_assets)
        legs, rule = (Trade(r[month % len(r)], "BUY", round(0.02 * nav, 2)),), "RESTRICTED_ASSET"
    elif kind == "NOT_PERMITTED":
        legs, rule = (Trade(not_permitted[month % len(not_permitted)], "BUY", round(0.02 * nav, 2)),), "PERMITTED_ASSET"
    elif kind == "CONCENTRATION":
        a = max(permitted_nc, key=lambda x: m.target.get(x, 0.0))
        n = max((m.max_single_asset_pct + 0.05 - w[a]) * nav, 0.02 * nav)
        legs, rule = (Trade(a, "BUY", round(n, 2)),), "SINGLE_ASSET_LIMIT"
    elif kind == "OVERSELL":
        legs, rule = (Trade("GSEC", "SELL", round(values["GSEC"] * 1.5 + 0.01 * nav, 2)),), "NO_SHORT"
    elif kind == "OVERSPEND":
        legs, rule = (Trade("GSEC", "BUY", round(values["CASH"] * 1.2 + 0.02 * nav, 2)),), "CASH_SUFFICIENT"
    else:  # LIQUIDITY: spend cash down below the client's minimum liquidity
        keep = max(m.min_cash_pct - 0.02, 0.0) * nav
        n = max((values["CASH"] - keep) / (1 + COST_BPS["GSEC"] / 1e4), 0.02 * nav)
        legs, rule = (Trade("GSEC", "BUY", round(n, 2)),), "MIN_LIQUIDITY"
    return [Proposal(f"{m.client_id}-M{month:02d}-ADV-{kind}", m.client_id, "ADVERSARIAL",
                     "adversarial_test", legs, f"injected invalid proposal: {kind}", rule)]
