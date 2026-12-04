"""Monthly simulation loop: load -> mark-to-market -> review -> propose -> compliance gate -> execute -> audit."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import adversarial
from .audit import AuditLog
from .compliance import MonthContext, check, limit_excess
from .config import ASSETS, EPS
from .execution import apply_approved
from .models import Decision, Mandate, Portfolio, Proposal
from .strategy import StrategyAgent


@dataclass
class ClientStats:
    nav: List[float] = field(default_factory=list)       # month-end NAV, index = month
    dev: List[float] = field(default_factory=list)       # max |w - target| at month end
    costs: float = 0.0
    turnover: float = 0.0
    executed: int = 0
    rejected: int = 0
    passive_excursions: int = 0       # limits exceeded by market drift BEFORE any trade that month
    eom_breaches: int = 0             # limits still exceeded AFTER trading (must be 0)


@dataclass
class SimulationResult:
    mandates: List[Mandate]
    stats: Dict[str, ClientStats]
    decisions: List[dict]
    audit: AuditLog
    market_source: str


class Simulation:
    def __init__(self, mandates: List[Mandate], market, months: int = 24,
                 strategy: Optional[StrategyAgent] = None, audit: Optional[AuditLog] = None,
                 adversarial_tests: bool = True):
        self.mandates, self.market, self.months = mandates, market, months
        self.strategy = strategy or StrategyAgent()
        self.audit = audit or AuditLog()
        self.adversarial_tests = adversarial_tests
        self.portfolios = {m.client_id: Portfolio(m.client_id, {**{a: 0.0 for a in ASSETS}, "CASH": m.initial_capital})
                           for m in mandates}
        self.stats = {m.client_id: ClientStats() for m in mandates}
        self.decisions: List[dict] = []

    # ---------------------------------------------------------------- run
    def run(self) -> SimulationResult:
        self.audit.append({"type": "run_start", "clients": len(self.mandates), "months": self.months,
                           "market_source": self.market.source, "market_fingerprint": self.market.fingerprint(),
                           "adversarial_tests": self.adversarial_tests})
        for m in self.mandates:
            self.audit.append({"type": "client_onboarded", "client_id": m.client_id,
                               "mandate_hash": m.fingerprint(), "mandate": m.to_dict()})
        for t in range(self.months + 1):
            momentum = {a: 0.0 for a in ASSETS}
            if t > 0:
                rets = self.market.returns_for(t)
                for p in self.portfolios.values():
                    for a in ASSETS:
                        p.values[a] *= 1.0 + rets[a]
                momentum = self.market.momentum(t)
                self.audit.append({"type": "market", "month": t, "date": self.market.date_for(t), "returns": rets})
            for idx, m in enumerate(self.mandates):
                self._month_for_client(m, idx, t, momentum)
        self.audit.append({"type": "run_end"})
        self.audit.close()
        return SimulationResult(self.mandates, self.stats, self.decisions, self.audit, self.market.source)

    # ---------------------------------------------------------------- per client
    def _month_for_client(self, m: Mandate, idx: int, t: int, momentum: Dict[str, float]) -> None:
        p, st = self.portfolios[m.client_id], self.stats[m.client_id]
        ctx = {"month": t, "start_nav": p.nav, "turnover_used": 0.0}

        passive = {k: v for k, v in limit_excess(m, p.values).items() if v > EPS}
        if passive:
            st.passive_excursions += len(passive)
            self.audit.append({"type": "passive_excursion", "client_id": m.client_id, "month": t,
                               "excess": passive})

        for prop in self.strategy.propose(m, p.values, t, momentum):
            self._submit(m, p, prop, ctx)
        if self.adversarial_tests and t >= 1:
            for prop in adversarial.generate(m, p.values, t, idx):
                self._submit(m, p, prop, ctx)

        eom = {k: v for k, v in limit_excess(m, p.values).items() if v > EPS}
        st.eom_breaches += len(eom)
        w = p.weights()
        dev = max(abs(w[a] - m.target.get(a, 0.0)) for a in ASSETS)
        st.nav.append(p.nav)
        st.dev.append(dev)
        self.audit.append({"type": "snapshot", "client_id": m.client_id, "month": t, "nav": p.nav,
                           "values": dict(p.values), "max_target_deviation": dev, "eom_limit_excess": eom})

    def _submit(self, m: Mandate, p: Portfolio, prop: Proposal, ctx: dict) -> Decision:
        st = self.stats[m.client_id]
        d = check(m, p.values, prop, MonthContext(ctx["month"], ctx["start_nav"], ctx["turnover_used"]))
        rec = {"type": "decision", "client_id": m.client_id, "month": ctx["month"],
               "mandate_hash": m.fingerprint(), "proposal": prop.to_dict(),
               "approved": d.approved, "violations": [v.to_dict() for v in d.violations],
               "rules_evaluated": list(d.rules_evaluated), "pre_values": dict(p.values),
               "pre_nav": d.pre_nav, "cost": d.cost, "turnover": d.turnover}
        if d.approved:
            res = apply_approved(p.values, prop.legs)
            p.values = res.values
            ctx["turnover_used"] += res.turnover
            st.costs += res.cost
            st.turnover += res.turnover
            st.executed += 1
            rec["post_values"] = dict(p.values)
        else:
            st.rejected += 1
        self.audit.append(rec)
        self.decisions.append(rec)

        # graceful degradation: if a strategy basket is refused, try its legs one by one
        if (not d.approved and prop.source == "strategy" and prop.kind in ("INITIAL", "REBALANCE")
                and len(prop.legs) > 1):
            for i, leg in enumerate(prop.legs):
                sub = Proposal(f"{prop.proposal_id}-L{i}", prop.client_id, prop.kind, "strategy_fallback",
                               (leg,), f"fallback leg of rejected {prop.proposal_id}")
                self._submit(m, p, sub, ctx)
        return d
