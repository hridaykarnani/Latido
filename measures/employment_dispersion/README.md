# Breadth and dispersion of employment across sectors (Amplitud y dispersión del empleo)

How widespread the year's change in employment is across sectors, and how far apart the sectors move. The data are
INE's employed persons by sector (`employed_sector_<key>`, the ENE's sections of economic activity of the place of
work, moving quarters, in the Banco Central's BDE since March 2013): twenty sectors, leaving out extraterritorial
bodies. Their 12-month changes are the ones INE's employment bulletin reports.

- Each moving quarter is compared with the same one a year earlier. Weights are each sector's share of employment a
  year earlier, so the weighted average of the sectors' growth is the total's growth exactly.
- Breadth: the share of employment in sectors whose employment grew, and how many of the twenty grew. The chart
  averages three moving quarters in a row, since commerce, a fifth of employment, moves the share by twenty points when
  its change crosses zero.
- Dispersion, after Lilien (1982): the weighted standard deviation of the sectors' growth around the total's.
- Benchmarks: the 12-month changes of seven sectors in August–October 2026 against INE's bulletin No. 337 (transport
  +8.3%, education +5.3%, construction +4.3%, information and communications −18.9%, other services −11.5%,
  manufacturing −4.7%, finance and insurance −11.4%).

- `build.py` rebuilds the measure from the committed data with plain pandas (shared readers in `../_common.py`).
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/employment_dispersion/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/empleo/
