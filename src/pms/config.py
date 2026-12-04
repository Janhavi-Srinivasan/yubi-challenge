"""Global constants. Every rule threshold that is not client-specific lives here."""
EPS = 1e-9          # tolerance on weight comparisons
CCY_TOL = 1e-6      # tolerance on currency comparisons

ASSETS = ("CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID", "EQ_SMALL")
NON_CASH = tuple(a for a in ASSETS if a != "CASH")
EQUITY = frozenset({"EQ_LARGE", "EQ_MID", "EQ_SMALL"})

# Annualised volatility used for the (deliberately conservative, no-diversification)
# portfolio risk score = sum(w_i * vol_i).
ANNUAL_VOL = {"CASH": 0.005, "GSEC": 0.04, "CORP": 0.05, "GOLD": 0.15,
              "EQ_LARGE": 0.16, "EQ_MID": 0.20, "EQ_SMALL": 0.25}

# One-way proportional transaction cost in basis points, paid from cash.
COST_BPS = {"CASH": 0.0, "GSEC": 10.0, "CORP": 15.0, "GOLD": 20.0,
            "EQ_LARGE": 10.0, "EQ_MID": 25.0, "EQ_SMALL": 40.0}

# Suitability: minimum client horizon (months) required before BUYING the asset.
MIN_HORIZON_TO_BUY = {"EQ_MID": 24, "EQ_SMALL": 36}

MIN_TRADE_PCT = 0.001        # a leg smaller than 0.1% of NAV is churn -> unsuitable
MAX_BASKET_COST_PCT = 0.005  # a basket may not cost more than 50 bps of NAV
TACTICAL_TILT_PCT = 0.02     # strategy's momentum overlay size
MOMENTUM_LOOKBACK = 6        # months
ONBOARDING_TURNOVER_CAP = 1.0
