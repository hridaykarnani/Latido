# Job ads per unemployed person (Avisos por desocupado)

Job ads per unemployed person: INE's internet job-ads index (iali, 3-month average) over the
seasonally adjusted number of unemployed, employed_sa × u / (100 − u) with u the seasonally
adjusted unemployment rate (unemployment), as an index with the 2019 average = 100.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/labor_tightness/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
