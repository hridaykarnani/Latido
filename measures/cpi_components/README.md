# Components' contributions to 12-month inflation (Aportes de los componentes a la inflación en 12 meses)

Contributions of the CPI's broad components (services and goods without volatile items, volatile food, energy and
the other volatile items) to 12-month inflation, from the Banco Central's 2023-basket splice of the headline and
component indices (BDE, G073 series: `cpi_index_bcch`, `cpi_services_sv_index`, `cpi_goods_sv_index`,
`cpi_food_volatile_index`, `cpi_energy_volatile_index`, `cpi_rest_volatile_index`).

Within one INE basket (1998, 2008, 2013, 2018 and 2023) the CPI is a fixed-weight index, so the headline index is a
linear combination of the component indices: I_t = sum_i a_i I_i,t. The coefficients are fitted by least squares
over the basket's months and the December before it, when the new basket takes over at the old one's level. The
largest gap between the headline and the fitted combination (`cpi_component_fit_gap`, % of the headline) shows how
well that holds; with indices published to two decimals it should be a few thousandths of a percent.

Component i contributes a_i (I_i,t - I_i,s) / I_s to the change from s = t - 12 to t; when a basket took over in
December L between them, a_old,i (I_i,L - I_i,s) / I_s + a_new,i (I_i,t - I_i,L) / I_s. The contributions add up to
the headline index's 12-month change, which is compared with INE's published figure.

- `build.py` rebuilds the measure from the committed data with plain pandas and numpy (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/cpi_components/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
