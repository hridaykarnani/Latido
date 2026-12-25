# Broad dollar, carried day by day

The Federal Reserve publishes its nominal broad dollar index (H.10) once a week, on Mondays, with daily values through
the Friday before. Internacional carries it past the Fed's last day with the Fed's own formula and its 2026 trade
weights, applied to the Banco Central's daily parities of the 26 currencies, until the Fed's figures arrive.

- Site: `chilelatido/dollar.py` (`extend`), read by `Data.broad_dollar()` in `chilelatido/site/data.py`.
- Rebuild: `build.py`, from `data/fred/dtwexbgs.csv`, `data/series/fx_*.csv`, `data/series/usd_observed.csv` and
  `registry/fed_dollar_weights.csv`.
- Compared: the Fed's last value and the carried value of the latest market day.
- Benchmark: each Friday of 2026 carried to the next Thursday, against the Fed's own Thursday value. December 25, 2026:
  a mean gap of 0.09% (90th percentile 0.16%, largest 0.7%) over 2025 and 2026. With all 26 parities the daily changes
  correlate 0.94 with the Fed's and the weekly changes 0.98.
