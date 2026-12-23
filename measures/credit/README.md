# Real bank credit (Crédito bancario real)

Bank credit after inflation: the 12-month change of total bank loans (loans_total, a stock in
pesos) deflated by the 12-month change of INE's CPI index (cpi_index), in percent.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/credit/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
