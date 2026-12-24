# Próximo Imacec (next IMACEC): off the site

Kept off the site on December 24, 2026, at Hriday's request: the estimate is not good enough yet. The code
stays here and in `chilelatido/site/nowcast.py` (with `tests/test_nowcast.py`) for the next attempt.

The site's estimate of the IMACEC's 12-month change for the first month the Banco Central has not published yet,
total and non-mining, in two stages, and its out-of-sample record.

- **Early**, once the economists' survey (EEE) that asks about the month is out: the non-mining IMACEC's 12-month
  change in the month before, the difference in business days from the same month a year earlier and the EEE median.
- **With INE's indices**, once INE publishes them (a day or two before the IMACEC): the same plus INE's mining,
  manufacturing and electricity, gas and water production indices and its retail trade index, each as its 12-month
  change times its sector's share of GDP at current prices in the year before. The non-mining model leaves mining out.

Each month is fitted by least squares on the months before it only, without March 2020 to December 2021. The
structures were chosen on the errors from 2013 to 2019, and the record runs from January 2022, on today's (revised)
data. On December 23, 2026 (January 2022 to October 2026, 58 months), the mean absolute errors in percentage points
were:

| Estimate | Non-mining | Total |
|---|---|---|
| With INE's indices | 1.20 | 0.98 |
| Early | 1.26 | 1.42 |
| EEE median | 1.40 | 1.42 |
| Last published reading | 1.88 | 1.80 |

Diebold-Mariano tests of equal squared errors against the EEE (Newey-West variance, three lags), p-values: with INE's
indices 0.092 (non-mining) and 0.002 (total), early 0.111 and 0.734.

`build.py` rebuilds the record and the latest estimates without the site's code (it solves the normal equations
directly and counts business days with pandas' custom business day). `record_nowcast.py` here can keep every estimate as it is made
(`data/nowcast/estimates.csv`), for a real-time record. No workflow runs it while the estimate is off the site.
