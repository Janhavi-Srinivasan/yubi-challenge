from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Optional, Tuple

from .config import ASSETS


@dataclass(frozen=True)
class Mandate:
    client_id: str
    risk_category: str
    horizon_months: int
    min_cash_pct: float
    permitted_assets: FrozenSet[str]
    restricted_assets: FrozenSet[str]
    max_single_asset_pct: float
    max_equity_pct: float
    max_risk_score: float
    max_monthly_turnover: float
    rebalance_band: float
    initial_capital: float
    target: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "client_id": self.client_id, "risk_category": self.risk_category,
            "horizon_months": self.horizon_months, "min_cash_pct": self.min_cash_pct,
            "permitted_assets": sorted(self.permitted_assets),
            "restricted_assets": sorted(self.restricted_assets),
            "max_single_asset_pct": self.max_single_asset_pct,
            "max_equity_pct": self.max_equity_pct, "max_risk_score": self.max_risk_score,
            "max_monthly_turnover": self.max_monthly_turnover,
            "rebalance_band": self.rebalance_band, "initial_capital": self.initial_capital,
            "target": {a: self.target.get(a, 0.0) for a in ASSETS},
        }

    def fingerprint(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Trade:
    asset: str
    side: str       # "BUY" | "SELL"
    notional: float

    def to_dict(self) -> dict:
        return {"asset": self.asset, "side": self.side, "notional": self.notional}


@dataclass(frozen=True)
class Proposal:
    """An atomic basket of legs. Either every leg is approved or none is."""
    proposal_id: str
    client_id: str
    kind: str                       # INITIAL | REBALANCE | TACTICAL | ADVERSARIAL
    source: str                     # strategy | strategy_fallback | adversarial_test
    legs: Tuple[Trade, ...]
    rationale: str = ""
    expected_rule: Optional[str] = None   # only set for adversarial test proposals

    def to_dict(self) -> dict:
        return {"proposal_id": self.proposal_id, "client_id": self.client_id,
                "kind": self.kind, "source": self.source, "rationale": self.rationale,
                "expected_rule": self.expected_rule,
                "legs": [l.to_dict() for l in self.legs]}


@dataclass(frozen=True)
class Violation:
    rule: str
    kind: str       # COMPLIANCE | SUITABILITY
    detail: str

    def to_dict(self) -> dict:
        return {"rule": self.rule, "kind": self.kind, "detail": self.detail}


@dataclass
class Decision:
    proposal: Proposal
    approved: bool
    violations: Tuple[Violation, ...]
    rules_evaluated: Tuple[str, ...]
    pre_nav: float
    post_nav: float
    cost: float
    turnover: float     # one-way currency amount


@dataclass
class Portfolio:
    client_id: str
    values: Dict[str, float]

    @property
    def nav(self) -> float:
        return sum(self.values.values())

    def weights(self) -> Dict[str, float]:
        nav = self.nav
        return {a: (v / nav if nav > 0 else 0.0) for a, v in self.values.items()}
