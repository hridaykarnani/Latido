# Surprise indices and policy surprises (Índices de sorpresas y sorpresas de política)

How inflation, activity and the Consejo's decisions compared with the Banco Central's surveys, on Mercados (Sorpresas).

- **Data surprises:** the CPI's monthly change (INE, `cpi_var`) less the median of the last traders' survey of the same
  month (EOF, `eof_cpi`, which asks about that month), and the IMACEC's 12-month change (`imacec`) less the median of
  the economists' survey of the following month (EEE, `eee_imacec`, which asks about the month before). The surprises
  themselves are the [`surprises`](../surprises/) measure on Inflación.
- **Indices:** each surprise is divided by the standard deviation of that series' surprises outside March 2020 to
  December 2021 and capped at ±3. The index is the average of all the standardized surprises up to each month with
  weights 0.5^(k/3), k months back (a half-life of three months), the usual design of economic surprise indices.
  Chile's surveys ask only about the CPI and the IMACEC, so each index rests on one series. The IMACEC's actual figures
  are today's, revisions included: the archive keeps first prints only from December 2026 on.
- **Policy surprises:** each meeting's rate (`data/bcch/rpm.csv`) less the median of the last EOF "Próxima RPM" round
  (`eof_tpm`) taken before the meeting and no more than 21 days before it, in basis points to one decimal (the BDE
  gives the median to two decimals, so a median between two moves, 1.625%, reads 1.63%). Meetings with no such round
  (March 16, 2020) are left out, and so are the meetings the Banco Central's documents page does not list (February 2018
  to June 2019).
- **Support, on the site:** on the trading day after the 16 meetings through December 2026 that differed from the EOF,
  the 90-day swap rate (`spc_90d`) moved 23 bp on average one way or the other, against 3 bp after the other 82. The
  correlation between the surprise and that move is 0.81.

December 2026: inflation index +0.23 (November CPI), activity index −0.79 (October IMACEC). The December 15 meeting set
4.75%, 25 bp above the EOF median of December 10. 16 of 98 meetings since January 2015 differed from the median, 11 with a
higher rate than expected and 5 with a lower one.

- `build.py` rebuilds the values with plain pandas and numpy (the weights by hand, not pandas' `ewm`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/surprise_index/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
