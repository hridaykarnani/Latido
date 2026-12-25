# National income (Ingreso nacional)

Real gross national disposable income (`gndi_real`, the Banco Central's chained series, 2018 reference) beside real GDP
(`gdp_q`). National income starts from GDP and adds the effect of the terms of trade, net income from abroad and net
transfers, so when copper is dear it runs ahead of output.

- Both series are unadjusted, so each quarter is compared with the same quarter a year earlier.
- Growth since 2019 compares the latest four quarters with the four quarters of 2019.
- Benchmark: the third quarter of 2026 against the Banco Central's national accounts report (−0.3%).

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/national_income/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/actividad/
