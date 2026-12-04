"""Trade simulator. The ONLY place trade arithmetic is defined for the live system;
the compliance gate simulates with this same function, so 'checked' == 'executed'."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Tuple

from .config import ASSETS, CCY_TOL, COST_BPS
from .models import Trade


@dataclass
class SimResult:
    values: Dict[str, float]
    cost: float
    turnover: float                      # one-way: (buys + sells) / 2
    issues: List[Tuple[str, str]] = field(default_factory=list)  # (rule, detail)


def simulate_legs(values: Dict[str, float], legs: Iterable[Trade]) -> SimResult:
    v = {a: values.get(a, 0.0) for a in ASSETS}
    cost_total = buys = sells = 0.0
    issues: List[Tuple[str, str]] = []
    for leg in legs:
        c = leg.notional * COST_BPS[leg.asset] / 1e4
        if leg.side == "SELL":
            if v[leg.asset] < leg.notional - CCY_TOL:
                issues.append(("NO_SHORT",
                               f"sell {leg.notional:,.2f} {leg.asset} exceeds holding {v[leg.asset]:,.2f}"))
            v[leg.asset] -= leg.notional
            v["CASH"] += leg.notional - c
            sells += leg.notional
        else:
            v["CASH"] -= leg.notional + c
            v[leg.asset] += leg.notional
            buys += leg.notional
            if v["CASH"] < -CCY_TOL:
                issues.append(("CASH_SUFFICIENT",
                               f"buy {leg.notional:,.2f} {leg.asset} (+cost {c:,.2f}) leaves cash {v['CASH']:,.2f}"))
        cost_total += c
    return SimResult(v, cost_total, (buys + sells) / 2.0, issues)


def apply_approved(values: Dict[str, float], legs: Iterable[Trade]) -> SimResult:
    """Execute an already-approved basket. Refuses to run if arithmetic issues exist."""
    res = simulate_legs(values, legs)
    if res.issues:
        raise RuntimeError(f"executing a basket that should have been blocked: {res.issues}")
    return res
