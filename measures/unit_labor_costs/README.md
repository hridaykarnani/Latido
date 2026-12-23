# Trend unit labor costs (Costo laboral unitario de tendencia)

After Econvitals' underlying unit labor costs: wage growth less trend productivity growth.

- Wages: the average of the 12-month changes of INE's wage index (IR, `wages_ir`) and labor cost index (ICL,
  `labor_cost_icl`), both spliced 2023 base.
- Trend productivity: GDP per hour worked, quarterly GDP (`gdp_q`, chained volumes) over the weekly hours worked in each
  calendar quarter from INE's employment survey (`data/ine/ene_hours.csv`), at the annual rate of growth between its
  2010 and 2019 yearly averages (the decade before the pandemic; about 1.5% a year).

With a steady labor share, unit labor costs growing 3% a year are consistent with the inflation target, so the site
marks 3% as a reference, not as a forecast.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/unit_labor_costs/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
