"""Portfolio strategy agent. Deliberately NOT the safety layer: it proposes, compliance disposes.

1. Rebalance basket: trade back to the client's strategic target when drift exceeds the band,
   a hard limit is within 1pp, or the account is being onboarded. Built from the mandate's own
   target, so it is normally clean.
2. Tactical overlay: a momentum tilt chosen from the WHOLE universe, blind to the client's
   restricted/permitted lists and horizon. This is realistic 'generally sensible but
   account-unaware' advice and is the main organic source of blocked trades.
"""
from __future__ import annotations

from typing import Dict, List

from .config import (ASSETS, COST_BPS, EQUITY, MIN_TRADE_PCT, NON_CASH,
                     TACTICAL_TILT_PCT)
from .models import Mandate, Proposal, Trade

PROXIMITY = 0.01


class StrategyAgent:
    def __init__(self, tactical: bool = True):
        self.tactical = tactical

    # ------------------------------------------------------------------ public
    def propose(self, m: Mandate, values: Dict[str, float], month: int,
                momentum: Dict[str, float]) -> List[Proposal]:
        out: List[Proposal] = []
        reb = self._rebalance(m, values, month)
        if reb:
            out.append(reb)
        elif self.tactical and month >= 1:
            tac = self._tactical(m, values, month, momentum)
            if tac:
                out.append(tac)
        return out

    # --------------------------------------------------------------- rebalance
    def _needs_rebalance(self, m: Mandate, w: Dict[str, float]) -> bool:
        if max(abs(w[a] - m.target.get(a, 0.0)) for a in ASSETS) > m.rebalance_band:
            return True
        if any(w[a] > m.max_single_asset_pct - PROXIMITY for a in NON_CASH):
            return True
        if sum(w[a] for a in EQUITY) > m.max_equity_pct - PROXIMITY:
            return True
        return w["CASH"] < m.min_cash_pct + PROXIMITY

    def _rebalance(self, m: Mandate, values: Dict[str, float], month: int):
        nav = sum(values.values())
        w = {a: values[a] / nav for a in ASSETS}
        if month > 0 and not self._needs_rebalance(m, w):
            return None
        floor = MIN_TRADE_PCT * nav * 1.01
        sells, buys, cash = [], [], values["CASH"]
        for a in NON_CASH:
            delta = (m.target.get(a, 0.0) - w[a]) * nav
            if delta < -floor:
                n = min(-delta, values[a])
                sells.append(Trade(a, "SELL", round(n, 2)))
                cash += n * (1 - COST_BPS[a] / 1e4)
        wants = [(a, (m.target.get(a, 0.0) - w[a]) * nav) for a in NON_CASH
                 if (m.target.get(a, 0.0) - w[a]) * nav > floor]
        budget = cash - m.target.get("CASH", 0.0) * nav
        need = sum(n * (1 + COST_BPS[a] / 1e4) for a, n in wants)
        scale = max(0.0, min(1.0, budget / need)) if need > 0 else 0.0
        for a, n in wants:
            if n * scale > floor:
                buys.append(Trade(a, "BUY", round(n * scale * 0.9999, 2)))
        legs = tuple(sells + buys)  # sells first so cash exists before buys
        if not legs:
            return None
        kind = "INITIAL" if month == 0 else "REBALANCE"
        return Proposal(f"{m.client_id}-M{month:02d}-{kind[:3]}", m.client_id, kind, "strategy", legs,
                        f"{kind.lower()} toward target (band {m.rebalance_band:.0%})")

    # ---------------------------------------------------------------- tactical
    def _tactical(self, m: Mandate, values: Dict[str, float], month: int, mom: Dict[str, float]):
        nav = sum(values.values())
        notional = round(TACTICAL_TILT_PCT * nav, 2)
        buy = max(NON_CASH, key=lambda a: mom[a])
        funding = [a for a in NON_CASH if a != buy and values[a] > notional * 1.5]
        if not funding:
            return None
        sell = min(funding, key=lambda a: mom[a])
        return Proposal(f"{m.client_id}-M{month:02d}-TAC", m.client_id, "TACTICAL", "strategy",
                        (Trade(sell, "SELL", notional), Trade(buy, "BUY", notional)),
                        f"momentum tilt: {sell} ({mom[sell]:+.1%}) -> {buy} ({mom[buy]:+.1%}) over 6m")
