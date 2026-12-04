"""Client profile manager: 50 deterministic synthetic mandates across 5 risk categories."""
from __future__ import annotations

import random
from typing import Dict, List

from .compliance import risk_score
from .config import ASSETS, EQUITY, MIN_HORIZON_TO_BUY
from .models import Mandate

CATEGORIES = ["CONSERVATIVE", "MODERATE_CONSERVATIVE", "BALANCED", "GROWTH", "AGGRESSIVE"]

BASE_TARGET: Dict[str, Dict[str, float]] = {
    "CONSERVATIVE":          {"CASH": .10, "GSEC": .45, "CORP": .30, "EQ_LARGE": .10, "GOLD": .05},
    "MODERATE_CONSERVATIVE": {"CASH": .08, "GSEC": .30, "CORP": .27, "EQ_LARGE": .25, "EQ_MID": .05, "GOLD": .05},
    "BALANCED":              {"CASH": .05, "GSEC": .20, "CORP": .20, "EQ_LARGE": .35, "EQ_MID": .12, "GOLD": .08},
    "GROWTH":                {"CASH": .04, "GSEC": .10, "CORP": .10, "EQ_LARGE": .40, "EQ_MID": .20, "EQ_SMALL": .08, "GOLD": .08},
    "AGGRESSIVE":            {"CASH": .03, "GSEC": .04, "CORP": .03, "EQ_LARGE": .42, "EQ_MID": .25, "EQ_SMALL": .15, "GOLD": .08},
}
PERMITTED = {
    "CONSERVATIVE": {"CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE"},
    "MODERATE_CONSERVATIVE": {"CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID"},
    "BALANCED": {"CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID"},
    "GROWTH": set(ASSETS), "AGGRESSIVE": set(ASSETS),
}
RISK_CAP = {"CONSERVATIVE": .09, "MODERATE_CONSERVATIVE": .11, "BALANCED": .14, "GROWTH": .17, "AGGRESSIVE": .21}
HORIZON = {"CONSERVATIVE": (12, 60), "MODERATE_CONSERVATIVE": (24, 84), "BALANCED": (36, 120),
           "GROWTH": (60, 180), "AGGRESSIVE": (84, 240)}
MIN_CASH = {"CONSERVATIVE": (.08, .15), "MODERATE_CONSERVATIVE": (.05, .12), "BALANCED": (.03, .10),
            "GROWTH": (.02, .07), "AGGRESSIVE": (.02, .05)}
HEADROOM = 0.08   # distance from target to hard limit; strategy band (0.03) sits well inside it


def make_mandate(i: int, rng: random.Random, headroom: float = HEADROOM) -> Mandate:
    cat = CATEGORIES[i % len(CATEGORIES)]
    horizon = rng.randint(*HORIZON[cat])
    min_cash = round(rng.uniform(*MIN_CASH[cat]), 3)

    permitted = {a for a in PERMITTED[cat]
                 if not (a in MIN_HORIZON_TO_BUY and horizon < MIN_HORIZON_TO_BUY[a])}
    candidates = sorted(a for a in permitted if a not in ("CASH", "GSEC"))
    restricted = set(rng.sample(candidates, rng.choice([0, 0, 1, 1, 2]) if candidates else 0))
    # assets the category would hold but the horizon rule removed are restricted-by-suitability, not listed
    permitted -= restricted

    base = {a: w for a, w in BASE_TARGET[cat].items() if a in permitted}
    cash_t = max(BASE_TARGET[cat]["CASH"], min_cash + 0.04)
    rest = {a: w for a, w in base.items() if a != "CASH"}
    scale = (1.0 - cash_t) / sum(rest.values())
    target = {a: round(w * scale, 4) for a, w in rest.items()}
    target["CASH"] = round(1.0 - sum(target.values()), 4)
    target = {a: target.get(a, 0.0) for a in ASSETS}

    t_risk = risk_score(target)
    max_risk = round(max(RISK_CAP[cat], t_risk + 0.02), 4)
    eq_t = sum(target[a] for a in EQUITY)
    return Mandate(
        client_id=f"C{i + 1:03d}", risk_category=cat, horizon_months=horizon,
        min_cash_pct=min_cash, permitted_assets=frozenset(permitted),
        restricted_assets=frozenset(restricted),
        max_single_asset_pct=round(max(w for a, w in target.items() if a != "CASH") + headroom, 4),
        max_equity_pct=round(max(eq_t + headroom, 0.10), 4),
        max_risk_score=max_risk, max_monthly_turnover=0.35, rebalance_band=0.03,
        initial_capital=round(rng.uniform(0.5, 5.0) * 1e6, -3), target=target)


def generate_clients(n: int = 50, seed: int = 2024, headroom: float = HEADROOM) -> List[Mandate]:
    """`headroom` = distance from target weight to hard limit. Shrink it to stress the cure path."""
    rng = random.Random(seed)
    return [make_mandate(i, rng, headroom) for i in range(n)]
