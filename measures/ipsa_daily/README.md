# Daily IPSA (IPSA diario)

The IPSA's daily close and its change over a year, from the daily closes read from Yahoo Finance
(`data/licensed/ipsa_daily.csv`, written by `scripts/pull_ipsa.py`). Like Econvitals with the S&P 500,
the closes are shown on the site but the file is not committed: index data are licensed (MSCI since
September 1, 2026; S&P Dow Jones Indices before). Without the file, the check skips this measure.

Benchmark: the average of the daily closes in the latest month both sources have, against the
Banco Central's monthly IPSA (a monthly average of the same closes), within 0.3 percent.

- `build.py` rebuilds the measure with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/ipsa_daily/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
