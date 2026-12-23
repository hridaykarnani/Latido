# Productividad aparente del trabajo / Apparent labor productivity

Real GDP per weekly hour worked and per person employed, as 12-month changes, for the Actividad page.

- GDP: the Banco Central's quarterly GDP at chained prices (`gdp_q`), dated by the quarter's first month.
- Labor: INE's ENE table "Indicadores relacionados con horas trabajadas" (`data/ine/ene_hours.csv`, from
  `scripts/pull_ine_ene.py`). The moving quarters ending in March, June, September and December are calendar
  quarters. Weekly hours = people who reported hours × their average effective weekly hours, absent workers included.
- Both series are unadjusted, so each quarter is compared with the same quarter a year earlier. The measure is not
  adjusted for the composition of employment.

`build.py` rebuilds the two changes with plain pandas and the check compares them with the site's values.
