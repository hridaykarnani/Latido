# Formal jobs (Empleo formal)

Formal jobs: contributors to the unemployment insurance (Superintendencia de Pensiones,
data/sp/contributors.csv), 12-month change of the total, in percent.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/formal_jobs/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
