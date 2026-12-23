# Underlying inflation: the median of nine readings (Inflación de fondo: mediana de nueve lecturas)

After Econvitals' "ecumenical" underlying inflation, which takes the median of many measures at several horizons.

- Measures: INE's CPI (`cpi_index`) and CPI excluding food and energy (SAE, `cpi_sae`), both spliced, and the Banco
  Central's CPI excluding volatile items (`cpi_core_sv`, the 2023-basket splice).
- Horizons: the last 3 and 6 months, seasonally adjusted with the house STL adjustment (see `../cpi_momentum`) and
  annualized, and the last 12 months.
- Each measure is shifted by its average gap to the CPI's 12-month change in 2010-2019 (SAE ran about half a point below
  the CPI; excluding volatile items, about a tenth above), so all nine read as estimates of headline inflation's trend.
- The reading is the median of the nine numbers, for months with at least seven of them.

- `build.py` rebuilds the measure from the committed data (pandas, numpy and statsmodels' STL).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/underlying_median/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
