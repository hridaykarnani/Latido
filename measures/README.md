# House measures

One folder per measure that ChileLatido computes itself rather than copying from a source,
following the layout of Econvitals' replication repository (github.com/econvitals/replication):

- `build.py` rebuilds the measure from the data the pipeline commits (`data/series`, `data/sp`)
  with plain pandas and the shared readers in `_common.py`, without using the site's code.
  Some also define `benchmarks()`, which compare the measure with a figure the source publishes
  (for example, the division contributions add up to INE's 12-month CPI change).
- `check.json` names the values to compare with the site and the tolerance.
- `README.md` says what the measure is.

`python scripts/check_measures.py` runs every build, compares each value with what the site shows
(`chilelatido/site/measures.py`) and with the benchmarks, and writes the result, which the
Métodos page shows. The site workflow runs it before every build; a mismatch is flagged in the
run's annotations and on the page.

Not rebuilt here: the price changes from INE's CPI microdata, which need the full microdata
file (about 6 million rows) that the weekly INE job reads, and the labor market flows, which need
INE's ENE databases (about 38 MB each; `data/ine/ene_flows_source.json` records their SHA-256).
