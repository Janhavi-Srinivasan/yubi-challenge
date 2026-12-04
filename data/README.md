# Market data

By default the system generates a **deterministic synthetic** monthly series (seeded, stdlib-only,
includes a 3-month equity crisis with a bond/gold flight-to-quality). To use **real public data**, drop a CSV here and run:

    pms run --data data/market.csv --data-kind returns      # or: --data-kind nav

CSV format: header `date,CASH,GSEC,CORP,GOLD,EQ_LARGE,EQ_MID,EQ_SMALL`, one row per month, either decimal
monthly returns (`0.012`) or NAV / index levels. At least 24 rows are needed for the simulation; up to 12
earlier rows are used only for the momentum signal.

Suggested public proxies (choose per the assignment's data terms): large-cap equity TRI/index fund NAV, mid-cap and
small-cap equity index/fund NAVs, a government-securities index or gilt fund NAV, a corporate-bond fund NAV, a gold
ETF/fund NAV, and a liquid/overnight fund NAV as the cash proxy (e.g. AMFI NAV history or NSE/BSE index data).
