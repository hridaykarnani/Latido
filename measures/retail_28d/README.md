# Retail sales, 28 days (Ventas del comercio minorista, 28 días)

Retail sales (the BCCh's daily IVDCM): the average of the last 28 days against the same
28 days 52 weeks earlier, so weekdays line up. In percent.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/retail_28d/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/actividad/
