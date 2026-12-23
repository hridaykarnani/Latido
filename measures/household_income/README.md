# Ingreso disponible real de los hogares / Households' real disposable income

For the Hogares section of the Actividad page: households' gross disposable income (households and non-profit
institutions serving households, from the Banco Central's national accounts by institutional sector, `hh_disposable_income`,
nominal quarterly flows) divided quarter by quarter by the private consumption deflator (`consumption_deflator`, original
series, 2018 reference), then the last four quarters against the four before, in percent.

- Four-quarter sums avoid seasonal adjustment, which the Banco Central does not publish for this account.
- The saving rate and debt ratios on the same section are the Banco Central's own ratios, shown as published.

`build.py` rebuilds the growth rate with plain pandas and the check compares it with the site's value.
