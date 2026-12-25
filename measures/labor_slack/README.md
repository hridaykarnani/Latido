# Labor market slack (Holgura)

After Econvitals' measures of labor market tightness: four gauges on one axis, each as the number of standard
deviations it sits from its average of the twelve months to September 2019, before the social unrest of October 2019
and the pandemic. Positive always means a tighter market.

- The standard deviation is that of each gauge's monthly values since 2010 (2017 for job ads) leaving out March 2020 to
  December 2021. Job ads start in 2017, too short for a standard deviation of their own before 2019.
- Gauges: the employment rate of people aged 25 to 54 (INE's age-group table, seasonally adjusted by STL); the
  unemployment rate (INE's seasonally adjusted series, sign flipped); SU4 underutilization (INE's complementary
  indicators, seasonally adjusted by STL, sign flipped); job ads per unemployed person (2019 = 100).

- `build.py` rebuilds the measure from the committed data with pandas and statsmodels (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/labor_slack/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
