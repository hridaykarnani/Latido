# PIB por región / GDP by region

Growth of each region's GDP over the last four quarters against the four before, for the Regiones section of the
Actividad page, and the same for the sum of the regions.

- Source: the Banco Central de Chile's quarterly regional accounts, chained volumes with 2018 reference, unadjusted
  (`gdp_r01` to `gdp_r16`, Banco Central region codes; `gdp_regionalized`, the regionalized subtotal, which leaves out
  taxes on products and what is not assigned to a region).
- Growth = sum of the last four quarters / sum of the four before − 1, in percent. Comparing four quarters with four
  quarters avoids seasonal adjustment, which the Banco Central does not publish by region.
- The site also shows each region's share of GDP at current prices in the latest year (annual regional accounts,
  `gdp_nom_r01` to `gdp_nom_r16`) and the latest quarter's 12-month change; the check covers the four-quarter growth.

`build.py` rebuilds the growth rates with plain pandas and the check compares them with the site's values.
