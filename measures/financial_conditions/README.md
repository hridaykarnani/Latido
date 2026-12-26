# Financial conditions (Condiciones financieras)

A monthly index of how tight or loose financial conditions are in Chile, since February 1997, on Mercados.

Twelve indicators in four channels, each signed so that a higher value means tighter conditions:

| Channel | Indicator | Source |
|---|---|---|
| Monetary policy | TPM less the TPM economists expect 23 months ahead | Banco Central (`tpm`, EEE `eee_tpm_23m`) |
| | Real TPM less the long real rate | `tpm`, `eee_infl_11m` (from August 2001, when the TPM became nominal), the 8-year PRC `prc_8y` until August 2002, then the 10-year BCU `bcu_10y` |
| Bank credit | Banks tightening less banks easing their approval standards, the average of four segments | Banco Central's lending survey (`bls_standards_*`, quarterly) |
| | Mortgage rate (UF) less the 10-year BCU | `rate_housing_rm`, `bcu_10y` |
| Local markets | EMBIG Chile spread (log) | Banco Central de Reserva del Perú (JP Morgan's EMBIG), `data/bcrp/embig.csv` |
| | 5-year peso bond less the 5-year US Treasury (the IMF's local-currency sovereign spread), from September 2002 | `bcp_5y`, FRED `DGS5` (`data/fred/dgs5.csv`) with the Treasury par curve's 5-year yield after FRED's last day (`data/treasury/par_yields.csv`) |
| | IPSA, real change over 12 months (a fall is tighter) | `ipsa` (the Banco Central's monthly average), then the CMF index fund scaled to it (`data/cmf/ipsa_fund.csv`), deflated by the CPI (`cpi_var_hist`) |
| | Peso volatility (log), realized within each month, from the float in September 1999 | `usd_observed` |
| | Multilateral exchange rate, change over 12 months | `tcm` |
| External | US excess bond premium | Federal Reserve Board (`data/global/ebp.csv`) |
| | OFR financial stress index | Office of Financial Research (`data/global/ofr_fsi.csv`) |
| | Broad dollar, change over 12 months | FRED `DTWEXBGS`, `DTWEXB` scaled to it before 2006 |

- Each indicator is a z-score over the full months since January 1997 (each from its own start). A channel averages
  the z-scores it has each month and is scaled to unit standard deviation. The index averages the channels it has (at
  least three, so before September 2002 it runs without credit) and is scaled to unit standard deviation. Nothing is
  re-centered: zero means every indicator at its average, and the contributions add up to the index.
- The latest month is the month to date: the daily series are averaged up to the last day of the EMBIG, the 10-year
  BCU and the OFR index, once that month has five days of the EMBIG. An indicator not yet published carries its last
  value for up to three months (five for the quarterly survey). The averages and scales leave out the month to date.
- Why these indicators and how the index forecasts activity in real time: [`research/fci`](../../research/fci/).

Checked values: the latest month, each channel's contribution in it, four episodes (October 1998, December 2008,
April 2020, November 2022), the average of the full months, and the correlation with the IMF's index for Chile
(`data/imf/fci_chile.csv`, the April 2017 GFSR's Figure 3.2, January 1999 to June 2016) in levels and in 12-month
changes over their full months in common.

- `build.py` rebuilds the index from the committed data with plain pandas and numpy.
- `check.json` lists the values compared with the site (`chilelatido/site/measures.py`) and the tolerance.
- Run it alone: `python measures/financial_conditions/build.py`. Run every check: `python scripts/check_measures.py`.
- On the site: https://hridaykarnani.github.io/Latido/mercados/
