# Inflation trend: median and trimmed mean (Tendencia de la inflación: mediana y media recortada)

Trend measures of 12-month inflation across the CPI's products (2023 basket), rebuilt from
INE's indices by product (data/ine/cpi_products.csv: month, code, name, weight, index).

For the latest month m with an index a year earlier: each product's 12-month change
x_i = I_i,m / I_i,m-12 - 1 is weighted by w_i I_i,m-12 (basket weight times last year's index),
so that the weighted mean of the x_i is the CPI's 12-month change. Then:
- weighted median: the change at which the cumulative weight, products sorted by change, reaches half;
- trimmed mean: the weighted mean of the middle 80% of the weight (10% off each end, the boundary
  products counting in part);
- share above 3%: the weight of the products whose change exceeds 3%.
Benchmark: the untrimmed weighted mean against INE's published 12-month CPI change (cpi_yoy).

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/cpi_trend/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
