# Divisions' contributions to 12-month inflation (Aportes de las divisiones a la inflación en 12 meses)

Contributions of the 13 CPI divisions to 12-month inflation, rebuilt from the BDE's
division indices and 2023-basket weights (cpi_div01..13, cpi_w01..13).

contribution_i = w_i (I_i,t - I_i,t-12) / sum_j w_j I_j,t-12, in percentage points;
the contributions add up to the 12-month change of the weighted index, which should
match INE's published 12-month CPI change (cpi_yoy) up to rounding.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/cpi_contributions/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
