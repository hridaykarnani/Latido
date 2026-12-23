# Inflation compensation and the swap-implied path (Compensación inflacionaria y trayectoria implícita en swaps)

What market prices imply: the 2-year inflation compensation and the swap-implied path
of the overnight rate.

Inflation compensation: the 2-year peso swap rate minus the 2-year UF swap rate (spc_2y,
spc_2y_uf), on their latest common day.
Swap path: SPC swaps fix the average overnight rate over their term, so the average
expected between tenors t1 and t2 is (r2 t2 - r1 t1) / (t2 - t1), with the 90-day,
180-day, 360-day and 2-year swaps on their latest common day.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/market_expectations/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
