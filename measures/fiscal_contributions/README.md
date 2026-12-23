# What drives tax revenue and spending (Qué mueve la recaudación y el gasto)

The real change of 12-month sums of tax revenue and of spending against the 12 months before, each sum deflated by the
average CPI of its months, and each part's contribution in percentage points; the contributions add up to the change.
Tax revenue is the budgetary central government's, which the BDE details by tax (VAT; income taxes; specific taxes on
fuels and tobacco; foreign trade, legal acts and other taxes). Spending is the total central government's (subsidies and
grants; pension benefits; personnel; investment and capital transfers; goods and services, interest and other).

The method gives tax revenue −16.6% real in 2023 against 2022, as Dipres's table of the budgetary central government's
operations reports (Cuadro 7, 2023/2022).

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/fiscal_contributions/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/fiscal/
