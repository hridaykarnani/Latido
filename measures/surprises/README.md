# CPI and IMACEC surprises (Sorpresas del IPC y del IMACEC)

Surprises against the Banco Central's surveys, for the latest month with both numbers.

CPI: INE's monthly change (cpi_var) minus the median of the last financial traders' survey
(EOF, eof_cpi) taken in the same month, which asks about that month.
IMACEC: the 12-month change of the IMACEC (imacec) minus the economists' survey median (EEE,
eee_imacec) of the following month, which asks about the month before it.

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/surprises/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/inflacion/
