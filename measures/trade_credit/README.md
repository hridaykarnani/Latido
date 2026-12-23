# Trade credit between firms

The Banco Central's indicators of trade credit between firms (ICCE, an experimental statistic) split domestic sales
with an electronic invoice by credit tranche: the days between the invoice's issue and its due date (0, 1 to 30, 31 to
60, 61 to 90, 91 and more), with each tranche's average term. Over the last 12 months, the site shows:

- the share of sales paid on the spot (0 days) and the share at more than 30 days;
- the average term of sales on credit: each tranche's average term weighted by its sales.

`build.py` rebuilds the three values from `data/series/icce_amount_*.csv` and `icce_term_*.csv` with plain pandas.
`benchmarks()` compares the 2022 shares with the Banco Central's technical note on the ICCE (November 2023): 60% of
sales with up to 30 days of credit (within one percentage point) and 77% with some credit (within one and a half,
since the data have been revised).
