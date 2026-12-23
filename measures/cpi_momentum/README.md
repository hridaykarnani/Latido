# Inflation's pace over the last three months (Ritmo de la inflación en los últimos tres meses)

The last three months against the three before, seasonally adjusted and at an annual rate, for the CPI excluding
volatile items and its services and goods (the Banco Central's 2023-basket splice: `cpi_core_sv`,
`cpi_services_sv_index`, `cpi_goods_sv_index`).

Neither INE nor the Banco Central publishes a seasonally adjusted CPI in the BDE, so the adjustment is a house one:
STL (seasonal-trend decomposition by LOESS) on the log of each index from January 2005, with period 12, a seasonal
smoother of 23 months (the pattern can drift slowly as baskets change) and the robust fit (one-off jumps stay out of
the seasonal pattern). The adjusted index is the index over its seasonal factor. Like any seasonal adjustment, the
latest months are revised as new data come in.

The benchmark compares the adjusted core index's 12-month change with the published one: an adjustment that only
moves months within the year leaves it nearly unchanged (within 0.1 point).

- `build.py` rebuilds the measure from the committed data (pandas, numpy and statsmodels' STL).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/cpi_momentum/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
