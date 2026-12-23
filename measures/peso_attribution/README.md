# What moved the peso (Qué movió el peso)

A house measure after the Banco Central's own reading of the peso, which names the global dollar and copper among its
drivers. It splits the change in the peso's value in dollars over the last 52 weeks into three parts:

- **Global dollar:** the Federal Reserve's nominal broad dollar index (FRED, `DTWEXBGS`).
- **Copper:** the London Metal Exchange price the Banco Central publishes (`copper_lme`).
- **Other factors:** the rest, everything the model does not separate (interest rates, activity, domestic risk).

Method:

- The dólar observado (`usd_observed`) and copper are dated by the Banco Central on the business day after the
  market's, so both move back one business day, to the day the Fed's index is dated by.
- Weekly points every seven days back from the last day the three series share, each the last value on or before the
  day and no older than a week. Changes are 100 times log changes.
- Least squares with a constant of the peso's weekly change (in dollars per peso, so a rise is a stronger peso) on the
  dollar's and copper's, over the last 156 weeks (three years).
- A factor's part is its coefficient times its summed change over the last 52 weeks. The rest is the remainder. The
  parts are rescaled to add up to the peso's percentage change.

The rate gap (Chile's 2-year swap rate, `spc_2y`, minus the 2-year Treasury yield, FRED `DGS2`) was tested and left
out. Over every three-year window of weekly data ending since 2016 (573 windows, Friday to Friday, December 23, 2026),
its coefficient was negative in 88% of them, the opposite of what a wider gap in Chile's favor should do, because
rates move with the peso rather than ahead of it. Adding it raised the fit (R²) by at most 0.04, and by 0.005 at the
median. With the dollar and copper alone, R² was between 0.30 and 0.44 at each year end since 2016 (0.42 in December 2026).

On the site the chart shows the split at each month's last weekly point, each with its own coefficients from the three
years before it (no look-ahead).

- `build.py` rebuilds the latest split from the committed data with plain pandas and numpy.
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/peso_attribution/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/internacional/
