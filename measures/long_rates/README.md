# Long rates (Tasas largas)

The plan's long-rate decomposition: the 10-year yield in pesos split into its parts, and compared with the United
States.

- **Parts:** the 10-year yield in pesos (BCP/BTP, `bcp_10y`) is the 10-year yield in UF (BCU/BTU, `bcu_10y`, a real
  yield) plus inflation compensation, the difference between the two. Both are the Banco Central's daily averages of
  secondary-market trades, so a day counts only when both traded.
- **Against the United States:** the 10-year yield in pesos minus the 10-year Treasury yield (FRED `DGS10`, the
  Federal Reserve's H.15, public domain). The gap mixes the peso's expected depreciation, the inflation difference and
  risk premia.
- The latest values use the last day the three yields share, and each change over a year uses the last day they share
  a year earlier or before, so the parts add up exactly: the change in the peso yield is the real yield's change plus
  compensation's, and also the Treasury's change plus the gap's.
- **Gap and dollar:** the monthly average gap (over the days both yields have a value, bp) and the 12-month change in
  the observed dollar's monthly average (%), on one axis in standard deviations from their averages since 2004 (one
  deviation: 84 bp of gap and 10.9 points of the dollar's change, December 2026), and their correlation over the last
  ten years of months (0.30 from January 2017 to December 2026: with a wider gap, the dollar tended to be rising, a
  weaker peso). It describes how they moved together, it does not test anything.
- The UF follows the CPI with a lag of about a month and a half. At ten years that moves the compensation by a few
  basis points, so it is not corrected.

On the site the parts are also charted as monthly averages over the days both Chilean yields traded, and the gap as
monthly averages over the days both the peso yield and the Treasury yield have a value.

- `build.py` rebuilds the latest values from the committed data with plain pandas.
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/long_rates/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
