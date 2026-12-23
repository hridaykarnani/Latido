# Employment and participation rates (Tasas de ocupación y participación)

Employment and participation rates from INE's employment survey (ENE), unadjusted.

The working-age population (15 and over) is the labor force plus the population outside it,
summed over the 24 sex and age groups the BDE publishes (inactive_h15..h70, inactive_m15..m70).
employment rate = employed / population; participation rate = labor force / population.
Check: 1 - employment / participation is the unemployment rate, which INE publishes.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/labor_rates/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
