# Real wages (Salarios reales)

Real wages: the 12-month change of INE's nominal wage index (IR, wages_ir) deflated by
the 12-month change of INE's CPI index (cpi_index).

real = (W_t / W_t-12) / (P_t / P_t-12) - 1, in percent.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/real_wages/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
