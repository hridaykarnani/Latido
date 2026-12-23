# Subutilización e informalidad / Underutilization and informality

Broad measures of labor underutilization (INE's SU1 to SU4) and the informal employment rate, from the
levels in INE's ENE tables ("Indicadores complementarios a la tasa de desocupación" and "Informalidad laboral y
tasa de ocupación informal"), which `scripts/pull_ine_ene.py` downloads into `data/ine/ene_underutilization.csv`
and `data/ine/ene_informality.csv`. Unadjusted moving quarters, dated by their last month.

- SU1 = (unemployed + available starters) / (labor force + available starters)
- SU2 adds involuntary part-time workers to the numerator
- SU3 = (unemployed + available starters + potential labor force) / extended labor force, where the extended labor
  force is the labor force plus available starters and the potential labor force
- SU4 adds both involuntary part-time workers and the potential labor force
- informal employment rate = informal / (formal + informal) employed

`build.py` rebuilds them with plain pandas; the check compares the latest SU3, SU4 and informality rate with what the
site shows (which uses INE's printed rates). Benchmarks: the rebuilt rates against INE's printed ones, and the table's
unemployment rate against the unadjusted rate the BDE republishes for the same quarter.
