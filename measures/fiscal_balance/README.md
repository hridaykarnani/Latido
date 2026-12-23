# Fiscal balance, % of GDP (Balance fiscal, % del PIB)

The central government's balance over 12 months as a percent of GDP: total revenue minus total
spending (fiscal_revenue, fiscal_spending; CLP millions), summed over the last 12 months, over
nominal GDP of the four quarters ending with the month's quarter (gdp_nominal_q; CLP billions),
or the latest four quarters for months after the last published quarter.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/fiscal_balance/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/fiscal/
