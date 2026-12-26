# Policy rules (Reglas de política)

The TPM against Taylor-type rules, monthly since September 2016, on Mercados.

Rule: neutral TPM + 1.5 × (inflation − 3) + b × gap, with b = 0.5 (Taylor 1993) and b = 1 (Taylor 1999, the
"balanced approach"), each with two inflation measures:

- **Neutral TPM:** the Banco Central's own estimate in force each month, the midpoint of the range each IPoM set
  (`registry/neutral_rate.csv`, one row per revision with its document): 4.25% from September 2016, 4.0% from June
  2019, 3.5% from June 2021, 3.75% from December 2022, 4.0% from December 2023 and 4.25% from December 2025. Add a
  row when an IPoM revises it.
- **Inflation:** the EEE's expected inflation 11 months ahead (the month's survey), or the CPI excluding volatile items
  over 12 months (`cpi_core_sv_yoy`, the BCCh's 2023-basket splice). Target 3%.
- **Gap:** 100 × log of the seasonally adjusted non-mining IMACEC less 100 × log of its Hodrick–Prescott trend
  (λ = 129,600), each month's filter run on the data up to that month only. The Banco Central does not publish its
  own estimate as a series.
- **Ragged edge:** the rules reach the survey's month. Core inflation and the gap carry their last value for up to
  two months. The TPM is the rate in force at the end of each month.

December 2026: neutral 4.25%, expected inflation 3.3%, core 3.4% (November), gap −2.2% (October). Taylor 3.6% with
expectations and 3.7% with core. The balanced rule gives 2.5% and 2.6%. The TPM is 4.75%.

- `build.py` rebuilds the values with plain pandas and numpy, with its own Hodrick–Prescott filter. The site uses
  statsmodels' filter, and the two agree to about 1e-8.
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/policy_rules/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
