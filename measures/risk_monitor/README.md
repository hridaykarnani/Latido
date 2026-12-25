# Risk monitor and recession signals

Page: Riesgos. Site code: `chilelatido/site/risk.py`.

Each indicator is placed in its own history by its percentile: the share of its months or quarters with a value as risky
as the latest or less, so 100 is the riskiest on record. A high percentile always means more risk: more household and
firm debt, delinquency, uncertainty, financial stress, sovereign spread, external and public debt, and a flatter yield
curve, tighter lending standards, a lower current account or net international investment position. The site also
scores house prices against wages, the IPSA's fall from its 12-month high, interest on public debt and the fiscal
balance, which need more steps than a single file and are not rebuilt here.

The signals are rules checked against the falls in GDP since 1996 (two quarters in a row): the inverted curve, unemployment
0.5 points above its 12-month low, the real IPSA 20% below its 12-month high, copper 20% cheaper than a year earlier, the
IMCE below 50, the IPEC 10 points below a year earlier and the EMBIG 100 bp wider than a year earlier. `build.py`
rebuilds the readings of five of them.

Sources: Banco Central de Chile (BDE), CMF (`data/cmf/delinquency.csv`), JP Morgan's EMBIG through Peru's central bank
(`data/bcrp/embig.csv`).
