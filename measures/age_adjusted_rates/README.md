# Tasas ajustadas por edad / Age-adjusted rates

The participation and employment rates with the age structure of 2019 held fixed, so that the aging of the
population does not move them, in the spirit of Econvitals' age-adjusted labor rates.

- Data: INE's ENE table "Indicadores principales de empleo por tramo etario" (six groups: 15–24, 25–34, 35–44, 45–54,
  55–64, 65 and over), which `scripts/pull_ine_ene.py` writes to `data/ine/ene_ages.csv`.
- Weights: each group's average share of the population aged 15 and over in the moving quarters ending in 2019.
- Adjusted rate: the weighted sum of the groups' rates (labor force or employed over the group's population).

`build.py` rebuilds both rates with plain pandas; the check compares them with the site's values. The benchmark
compares the groups' combined participation rate with the national one from the BDE series.
