# GDP tracker from the IMACEC (Seguimiento del PIB con el Imacec)

GDP tracker: the quarter's GDP carried by the seasonally adjusted IMACEC (imacec_sa), the
Banco Central's monthly GDP proxy.

For the quarter of the latest IMACEC month, the months not yet published are held at the latest
level; the quarter's average against the previous quarter's average gives the growth at an annual
rate ((ratio)^4 - 1) and against the same quarter a year earlier the 12-month change.
Benchmark: for the latest quarter with official seasonally adjusted GDP (gdp_sa), the IMACEC's
quarterly growth at an annual rate against GDP's, within 2 points.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/gdp_tracker/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/actividad/
