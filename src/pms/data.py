"""Market data. Either load real monthly returns / NAVs from CSV, or generate a deterministic
synthetic series (stdlib only, seeded) that includes a crisis regime so rules are stressed."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from dataclasses import dataclass
from typing import Dict, List

from .config import ANNUAL_VOL, ASSETS, MOMENTUM_LOOKBACK

ANNUAL_MU = {"CASH": 0.05, "GSEC": 0.07, "CORP": 0.08, "GOLD": 0.08,
             "EQ_LARGE": 0.12, "EQ_MID": 0.14, "EQ_SMALL": 0.15}
# factor loadings: (equity, bond, gold); idiosyncratic = remainder of unit variance
LOADINGS = {"CASH": (0.0, 0.0, 0.0), "GSEC": (0.0, 0.95, 0.0), "CORP": (0.15, 0.85, 0.0),
            "GOLD": (0.10, 0.0, 0.90), "EQ_LARGE": (0.95, 0.0, 0.0),
            "EQ_MID": (0.93, 0.0, 0.0), "EQ_SMALL": (0.90, 0.0, 0.0)}


@dataclass
class MarketData:
    dates: List[str]
    returns: List[Dict[str, float]]
    source: str
    warmup: int  # rows before simulation month 1 (used only for momentum)

    @property
    def sim_months(self) -> int:
        return len(self.returns) - self.warmup

    def returns_for(self, t: int) -> Dict[str, float]:
        """Returns applied at the start of simulation month t (t >= 1)."""
        return self.returns[self.warmup + t - 1]

    def date_for(self, t: int) -> str:
        return self.dates[self.warmup + t - 1]

    def momentum(self, t: int) -> Dict[str, float]:
        end = self.warmup + t            # exclusive
        start = max(0, end - MOMENTUM_LOOKBACK)
        out = {}
        for a in ASSETS:
            g = 1.0
            for r in self.returns[start:end]:
                g *= 1.0 + r[a]
            out[a] = g - 1.0
        return out

    def fingerprint(self) -> str:
        blob = json.dumps(self.returns, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


def synthetic(months: int = 24, warmup: int = 12, seed: int = 7, crisis: bool = True) -> MarketData:
    rng = random.Random(seed)
    total = months + warmup
    crisis_start = warmup + max(months // 3, 1)
    rows, dates = [], []
    for i in range(total):
        in_crisis = crisis and crisis_start <= i < crisis_start + 3
        f_eq = rng.gauss(0, 1) + (-1.8 if in_crisis else 0.0)
        f_bd = rng.gauss(0, 1) + (0.5 if in_crisis else 0.0)
        f_au = rng.gauss(0, 1) + (0.4 if in_crisis else 0.0)
        volmult = 1.6 if in_crisis else 1.0
        row = {}
        for a in ASSETS:
            le, lb, lg = LOADINGS[a]
            idio = math.sqrt(max(1.0 - le * le - lb * lb - lg * lg, 0.0))
            z = le * f_eq + lb * f_bd + lg * f_au + idio * rng.gauss(0, 1)
            vm = volmult if a in ("EQ_LARGE", "EQ_MID", "EQ_SMALL") else 1.0
            r = ANNUAL_MU[a] / 12 + ANNUAL_VOL[a] / math.sqrt(12) * vm * z
            row[a] = round(max(r, -0.9), 8)
        rows.append(row)
        dates.append(f"M{i - warmup + 1:+03d}")
    return MarketData(dates, rows, f"synthetic(seed={seed},crisis={crisis})", warmup)


def load_csv(path: str, kind: str = "returns", months: int = 24) -> MarketData:
    """CSV header: date,CASH,GSEC,CORP,GOLD,EQ_LARGE,EQ_MID,EQ_SMALL ; one row per month.
    kind='returns' -> decimal monthly returns; kind='nav' -> price/NAV levels."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    missing = [a for a in ASSETS if a not in rows[0]]
    if missing:
        raise ValueError(f"CSV missing columns: {missing}")
    dates = [r["date"] for r in rows]
    levels = [{a: float(r[a]) for a in ASSETS} for r in rows]
    if kind == "nav":
        rets = [{a: levels[i][a] / levels[i - 1][a] - 1.0 for a in ASSETS} for i in range(1, len(levels))]
        dates = dates[1:]
    else:
        rets = levels
    if len(rets) < months:
        raise ValueError(f"need >= {months} monthly rows, got {len(rets)}")
    rets, dates = rets[-(months + 12):], dates[-(months + 12):]
    return MarketData(dates, rets, f"csv:{path}", len(rets) - months)
