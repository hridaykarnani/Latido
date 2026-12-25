# Past recessions (Recesiones anteriores)

After Econvitals' Recession Explorer: the latest fall in GDP beside the deepest recessions since 1996, each series
measured from the GDP peak.

- Chile has no official committee that dates its cycles. A recession here is two or more quarters in a row of falling
  seasonally adjusted GDP (`gdp_sa`), and its peak is the quarter before the first fall. The rule finds 1998, 2008-2009,
  2016-2017, 2019 and 2022; the comparison keeps those whose GDP fell at least 2% below the peak within three years
  (1998, 2008, 2019, which takes in the fall of the second quarter of 2020).
- The current episode starts at the highest GDP of the last eight quarters, when the latest GDP is below it.
- Compared here: GDP's change from the peak at the current episode's latest quarter, for every episode, and the change
  in the unemployment rate (INE's historical series, seasonally adjusted by STL, averaged by quarter).

- `build.py` rebuilds the values from the committed data with pandas and statsmodels (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/recession_paths/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/actividad/
