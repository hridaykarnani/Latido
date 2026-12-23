# Trade balance and weekly flows (Balanza comercial y flujos semanales)

Trade flows: the 12-month trade balance (goods exports FOB minus goods imports FOB, US$ millions,
exports_total and imports_fob) and the change of the last four weekly export periods against the
same periods a year earlier (exports_weekly; the Banco Central's weekly periods end on the 7th,
15th, 23rd and the month's last day, so a year earlier means the same calendar days).
Benchmark: the four weekly periods of the latest complete month add up to that month's exports.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/trade_flows/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/comercio/
