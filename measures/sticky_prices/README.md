# Precios rígidos y flexibles / Sticky and flexible prices

For the Cambios de precios section of the Inflación page, in the spirit of the Atlanta Fed's sticky-price CPI.

- Frequency: for each CPI product, the share of comparable quotes in INE's price microdata whose price changed from one
  month to the next, pooled over all months since 2024 (`data/ine/cpi_product_frequency.csv`, from
  `scripts/pull_ine_cpi.py`). Implied duration = −1 / ln(1 − frequency) months.
- Classification: a product whose price lasts more than 4.3 months on average is sticky, the rest flexible. Products are
  matched to INE's CPI table by code, else by name. Products INE withholds from the microdata (rent, utilities, education
  and others) are left out; the page says what share of the basket is covered.
- Aggregation: each group's index is the basket-weighted average of its products' indices (2023 basket), and the measure
  is its change against twelve months earlier.

`build.py` rebuilds both changes with plain pandas and the check compares them with the site's values.
