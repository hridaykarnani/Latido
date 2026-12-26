# House measures

One folder per measure that Latido computes itself rather than copying from a source,
following the layout of Econvitals' replication repository (github.com/econvitals/replication):

- `build.py` rebuilds the measure from the data the pipeline commits (`data/series`, `data/sp`)
  with plain pandas and the shared readers in `_common.py`, without using the site's code.
  Some also define `benchmarks()`, which compare the measure with a figure the source publishes
  (for example, the division contributions add up to INE's 12-month CPI change).
- `check.json` names the values to compare with the site and the tolerance.
- `README.md` says what the measure is.

`python scripts/check_measures.py` runs every build, compares each value with what the site shows
(`chilelatido/site/measures.py`) and with the benchmarks, and writes the result, which the
Métodos page shows. The site workflow runs it before every build; a mismatch is flagged in the
run's annotations and on the page.

Not rebuilt here: the price changes from INE's CPI microdata, which need the full microdata
file (about 6 million rows) that the weekly INE job reads, and the labor market flows, which need
INE's ENE databases (about 38 MB each; `data/ine/ene_flows_source.json` records their SHA-256).

## The measures

41 folders, by the page that shows each. `tests/test_layout.py` fails if a folder is missing here. Work that is not on the site yet is in [`research/`](../research/).

| Folder | Measure | Page | Benchmark against a published figure |
|---|---|---|---|
| [`composite_indicators`](composite_indicators/) | Composite activity and inflation indicators | Actividad |  |
| [`gdp_tracker`](gdp_tracker/) | GDP tracker from the IMACEC | Actividad | yes |
| [`household_income`](household_income/) | Households' real disposable income | Actividad |  |
| [`national_income`](national_income/) | Real national income beside GDP | Actividad | yes |
| [`productivity`](productivity/) | Apparent labor productivity | Actividad |  |
| [`recession_paths`](recession_paths/) | The latest fall in GDP beside past recessions | Actividad |  |
| [`regional_gdp`](regional_gdp/) | GDP by region | Actividad |  |
| [`retail_28d`](retail_28d/) | Retail sales, 28 days | Actividad |  |
| [`trend_gaps`](trend_gaps/) | Gap to the trend before October 2019 | Actividad |  |
| [`age_adjusted_rates`](age_adjusted_rates/) | Age-adjusted participation and employment rates | Empleo | yes |
| [`employment_dispersion`](employment_dispersion/) | Breadth and dispersion of employment across sectors | Empleo | yes |
| [`formal_jobs`](formal_jobs/) | Formal jobs | Empleo |  |
| [`labor_rates`](labor_rates/) | Employment and participation rates | Empleo | yes |
| [`labor_slack`](labor_slack/) | Four slack gauges on one scale | Empleo |  |
| [`labor_tightness`](labor_tightness/) | Job ads per unemployed person | Empleo |  |
| [`labor_underutilization`](labor_underutilization/) | Underutilization and informality | Empleo | yes |
| [`real_wages`](real_wages/) | Real wages | Empleo |  |
| [`unemployment_rise`](unemployment_rise/) | Rise in unemployment from its low | Empleo |  |
| [`unit_labor_costs`](unit_labor_costs/) | Trend unit labor costs | Empleo |  |
| [`cpi_components`](cpi_components/) | Components' contributions to 12-month inflation | Inflación | yes |
| [`cpi_contributions`](cpi_contributions/) | Divisions' contributions to 12-month inflation | Inflación | yes |
| [`cpi_momentum`](cpi_momentum/) | Inflation's pace over the last three months | Inflación | yes |
| [`cpi_trend`](cpi_trend/) | Inflation trend: median and trimmed mean | Inflación | yes |
| [`sticky_prices`](sticky_prices/) | Sticky and flexible prices | Inflación |  |
| [`surprises`](surprises/) | CPI and IMACEC surprises | Inflación |  |
| [`underlying_median`](underlying_median/) | Underlying inflation: the median of nine readings | Inflación |  |
| [`credit`](credit/) | Real bank credit | Mercados |  |
| [`ipsa_daily`](ipsa_daily/) | Daily IPSA | Mercados | yes |
| [`financial_conditions`](financial_conditions/) | Financial conditions index | Mercados |  |
| [`long_rates`](long_rates/) | Long rates | Mercados |  |
| [`policy_rules`](policy_rules/) | The TPM against Taylor-type rules | Mercados |  |
| [`surprise_index`](surprise_index/) | Surprise indices and policy surprises | Mercados |  |
| [`market_expectations`](market_expectations/) | Inflation compensation and the swap-implied path | Mercados |  |
| [`capital_flows`](capital_flows/) | Capital flows and the international investment position | Comercio | yes |
| [`trade_credit`](trade_credit/) | Trade credit between firms | Comercio | yes |
| [`trade_flows`](trade_flows/) | Trade balance and weekly flows | Comercio | yes |
| [`fiscal_balance`](fiscal_balance/) | Fiscal balance, % of GDP | Fiscal |  |
| [`fiscal_contributions`](fiscal_contributions/) | What drives tax revenue and spending | Fiscal |  |
| [`risk_monitor`](risk_monitor/) | Risk monitor and recession signals | Riesgos |  |
| [`peso_attribution`](peso_attribution/) | What moved the peso | Internacional |  |
| [`broad_dollar`](broad_dollar/) | The Fed's broad dollar index, carried day by day | Internacional | Friday to Thursday against the Fed's own |
