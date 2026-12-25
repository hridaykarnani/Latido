# Gap to the trend (Frente a la tendencia)

After Econvitals' Economy vs. Trend: how far each series is from the path it was on in the five years before the
social unrest of October 2019 and the pandemic.

- For each series, a straight line through its logarithm over the five years to September 2019 (monthly series) or the
  third quarter of 2019 (quarterly series), carried forward to today. Time is year + (month − 1)/12.
- The gap is 100 × (actual ÷ trend − 1). A price level above its trend is a cumulative gap, not an inflation rate.
- Series: the Banco Central's seasonally adjusted non-mining GDP, GDP, private consumption, investment and exports; real
  gross national disposable income as sums of four quarters; GDP per hour worked (quarterly GDP over INE's hours worked)
  as averages of four quarters; INE's seasonally adjusted employment; real wages (INE's wage index over the CPI) as a
  12-month average; the CPI.

- `build.py` rebuilds the measure from the committed data with plain pandas and numpy (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/trend_gaps/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/actividad/
