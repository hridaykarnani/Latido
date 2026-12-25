# A financial conditions index for Chile

The research behind the index on Mercados, Condiciones financieras (`chilelatido/site/fci.py`, rebuilt independently
in `measures/financial_conditions`). Written in December 2026.

**In one paragraph.** Eleven indicators in four channels: monetary policy, bank credit, local markets and external
conditions. Each indicator is signed so that up means tighter and is measured in standard deviations. Indicators weigh
equally within their channel and the channels weigh equally in the index. It runs monthly from February 1997; credit
joins in September 2002. Rules that never look at activity picked the indicators from about forty candidates. Each
month since 2006, the index was re-estimated with only the data published by then. Over 2006–2026, without the pandemic
months, it cut the error of forecasts of the non-mining IMACEC's annualized growth by 8%, 13% and 18% at 3, 6 and 12
months (Clark–West p ≤ 0.003). The benchmark is a forecast from recent growth alone. A principal-components index of
nine indicators like the starting point's improved the 3-month forecast by 3% and did nothing at 6 or 12 months. The
gains concentrate in 2006–2015, the decade of the global financial crisis. From 2016 the index ties the benchmark at 6
and 12 months.

## The starting point

The starting point was an index of a common type: a principal-components factor on nine monthly indicators since 1992.
- local financial: credit growth, the policy rate and the peso's change;
- local risk: the 10-year less 90-day spread, the corporate–sovereign spread, IPSA volatility and the EMBIG;
- international: the VIX and the Chicago Fed's NFCI.

That design has three problems for this site:
1. **Licensing.** The VIX and the NFCI are not in the public domain. The corporate–sovereign spread and IPSA volatility need data with
   no public source for the whole history: there are no public corporate bond yields in the BDE, and daily IPSA closes
   start in December 2020.
2. **A stress index.** A single common factor is dominated by market stress measures, which move together. Monetary
   policy then barely counts.
3. **No tested real-time content.** Rebuilt here with public stand-ins (the OFR index and the excess bond premium for
   the VIX and the NFCI, the peso's volatility for the IPSA's, the commercial lending spread for the corporate one), it
   barely helps forecast activity in real time (below).

## Data

Everything is public and comes through the site's pipeline. There is no new host except the two US agencies.

| Source | Series |
|---|---|
| Banco Central de Chile (BDE) | TPM, EEE (expected TPM 23 months ahead, expected inflation 11 months ahead), BCU 10-year, 8-year PRC (1992–2002), mortgage rate (UF), bank lending survey (four segments), IPSA (monthly average), CPI, observed dollar, multilateral exchange rate, plus the candidates below |
| CMF | the IT NOW MSCI IPSA fund's daily value, which extends the IPSA past the BDE's last month (`chilelatido/cmf.py`) |
| Banco Central de Reserva del Perú | JP Morgan's EMBIG spreads (`data/bcrp/embig.csv`) |
| Federal Reserve Board | excess bond premium and GZ spread, monthly since 1973 (`data/global/ebp.csv`, public domain) |
| Office of Financial Research | financial stress index and its parts, daily since 2000 (`data/global/ofr_fsi.csv`, a US government work) |
| FRED (Federal Reserve) | broad dollar index (DTWEXBGS, and DTWEXB before 2006), 10-year Treasury and TIPS yields |

Two series were added to the registry for this work:
- `prc_8y`: the 8-year PRC, which carries the long real rate back before the BCU starts in September 2002. The two meet
  without a jump (3.40% in August 2002, 3.55% in September).
- `onshore_spread_90d`: the onshore dollar spread, a candidate that failed the rules.

## Screening the candidates

`panel.py` builds every candidate, signed so that higher is tighter. `screen.py` applies the rules over the index's
window and writes `results/screen.csv`. No rule looks at activity. The rules:

1. **A clear sign.** The direction must not depend on the episode. US Treasury yields fail this: they rise in good
   times and in tightening cycles alike.
2. **No long-run trend.** The candidate is out if a linear trend explains 40% or more of its variance in 1997–2026.
   Otherwise a structural drift reads as decades of ever looser or tighter conditions. Any threshold between 0.28 and
   0.47 picks the same set: the policy gap's 0.276 is the highest kept, and the emerging-market EMBIG's 0.477 the
   lowest left out for its trend.
3. **Coherence with its channel.** The average correlation with the channel's kept indicators must be at least 0.15.
   An indicator built from the same series as a kept one is compared with the others only.
4. **One measure per source, and no composites.** No index that contains others, and no two transformations of the
   same series.
5. **Coverage.** It starts by early 2003, so the index has its full composition before the global financial crisis.
   It also has no gaps and is published soon enough to be current.

| Channel | Candidate | From | Trend R² | Coherence | Decision |
|---|---|---|---|---|---|
| Policy | TPM less the EEE's expected TPM in 23 months | 2001-09 | 0.28 | 0.92 | **kept** |
| Policy | Real TPM less the long real rate (PRC, then BCU) | 1997-02 | 0.03 | 0.92 | **kept** |
| Policy | Real TPM less the 10-year BCU only | 2002-09 | 0.20 | 0.92 | same as the kept one, shorter |
| Policy | Real TPM | 1997-02 | 0.15 | 0.82 | in the kept slope |
| Policy | TPM less the 2-year swap | 2005-01 | 0.17 | 0.93 | redundant with the policy gap, starts 2005 |
| Policy | TPM less the 90-day PDBC rate | 2001-08 | 0.05 | 0.18 | gaps: 205 of 304 months |
| Policy | Long real rate, change in 12 months | 1997-01 | 0.04 | 0.10 | not coherent |
| Policy | 10-year nominal rate, change in 12 months | 2005-07 | 0.01 | −0.13 | not coherent |
| Policy | 10-year real rate, change in 12 months | 2003-09 | 0.04 | 0.02 | not coherent |
| Credit | Lending standards, average of four segments (survey) | 2003-01 | 0.06 | 0.50 | **kept** |
| Credit | Lending standards by segment (four) | 2003-01 | ≤0.07 | 0.41–0.48 | same source as the average |
| Credit | Mortgage rate (UF) less the 10-year BCU | 2002-09 | 0.18 | 0.50 | **kept** |
| Credit | Commercial lending rate less interbank | 2002-01 | 0.03 | 0.03 | not coherent |
| Credit | Consumer lending rate less interbank | 2002-01 | 0.50 | −0.18 | trend |
| Credit | Gross bank spread, 90 days to 1 year | 1997-01 | 0.00 | −0.12 | not coherent |
| Credit | Lending less deposit rate, 30–89 days | 1997-01 | 0.36 | 0.10 | not coherent |
| Credit | Bank deposit rate (market) less 90-day swap | 2007-02 | 0.39 | −0.10 | not coherent, starts 2007 |
| Credit | Deposit rate less interbank | 1997-01 | 0.10 | −0.04 | not coherent |
| Credit | Interbank rate less TPM | 2001-08 | 0.04 | −0.04 | not coherent |
| Credit | Onshore dollar spread, 3 months | 2007-02 | 0.04 | −0.14 | not coherent, starts 2007 |
| Credit | Real bank credit, change in 12 months | 1997-01 | 0.33 | 0.04 | not coherent (credit follows activity) |
| Local | EMBIG Chile (log) | 1999-05 | 0.00 | 0.46 | **kept** |
| Local | IPSA, real change in 12 months | 1997-01 | 0.00 | 0.42 | **kept** |
| Local | IPSA below its 12-month high | 1997-01 | 0.03 | 0.35 | same source as the real change, which is symmetric (booms and busts) |
| Local | Peso volatility (log), from the float in September 1999 | 1999-09 | 0.13 | 0.21 | **kept** |
| Local | Multilateral exchange rate, change in 12 months | 1997-01 | 0.00 | 0.35 | **kept** |
| Local | Banco Central's local stress index | 2007-12 | 0.01 | 0.43 | a composite of indicators already in |
| Local | House prices, real change in 12 months | 2003-01 | 0.06 | 0.27 | too late: its latest quarter is two quarters old |
| External | US excess bond premium | 1997-01 | 0.04 | 0.61 | **kept** |
| External | US GZ credit spread | 1997-01 | 0.13 | 0.55 | contains the excess bond premium |
| External | OFR financial stress index | 2000-01 | 0.11 | 0.57 | **kept** |
| External | OFR index: emerging markets, volatility | 2000-01 | ≤0.03 | 0.51–0.61 | parts of the OFR index |
| External | EMBIG emerging markets (log) | 1998-01 | 0.48 | 0.49 | trend |
| External | Broad dollar, change in 12 months | 1997-01 | 0.00 | 0.30 | **kept** |
| External | US 10-year yield, change in 12 months | 1997-01 | 0.07 | −0.28 | sign not clear, not coherent |
| External | US 10-year TIPS yield | 2003-01 | 0.07 | 0.03 | not coherent |

The credit channel is the thinnest. It has no long public series that passes: the lending spreads available before
2002 either trend or do not move with the survey.

## The index

- Each indicator is a z-score over its full months since January 1997, each from its own start.
- A channel is the average of its indicators observed that month, divided by the standard deviation of that average.
- The index is the average of the channels observed (at least three), divided by its own standard deviation.
- Nothing is re-centered. Zero means every indicator at its average, and an indicator's contribution is its z-score
  times its weight that month, 1 / (S × channels observed × S_c × indicators of its channel observed). So the
  contributions add up to the index.
- At the ragged edge, an indicator not yet published carries its last value: up to three months, five for the
  quarterly survey. The site's latest month is the month to date.
- Before September 2002, the index runs without credit. The history starts in February 1997, when the TPM series
  starts.

**Why equal weights.** The alternatives were compared (table below):
- **Probabilistic principal components within each channel.** Indistinguishable.
- **Maximum-likelihood factor within each channel.** Slightly worse. It also hits Heywood cases: one indicator takes
  the whole channel, such as the policy gap or the excess bond premium.
- **One common factor on the eleven indicators.** Close at 3 months, worse at 12 and for the total IMACEC.

With nothing to choose between them on forecasts, equal weights are the simplest to explain and to decompose. Equal
channels also keep monetary policy in the index on purpose. With a principal-components factor on nine indicators like
the starting point's, the EMBIG, the OFR index and the excess bond premium take 59% of the weights and the TPM 9%.
November 2022, in the middle of the hiking cycle, then reads a fifth of December 2008 (1.1 against 5.0). With channels
it reads half (1.9 against 3.7).

## Testing against activity in real time

`evaluate.py` and `run_all.py`:
- **Origins.** Each month from January 2006 to the last month with an outcome. At each origin the index is estimated
  again with the data available then: each indicator is lagged by its publication delay. Market data and surveys
  have no lag. Monthly bank rates and the excess bond premium lag one month. The lending survey becomes available the
  month after its quarter. The ragged edge is carried as on the site.
- **Target.** Annualized growth of the seasonally adjusted IMACEC from t−1 (the last month known) to t+h, for h = 3, 6
  and 12. The non-mining IMACEC is the main target and the total IMACEC is a robustness check.
- **Benchmark and model.** The benchmark is OLS on a constant and growth over the 3 and 12 months to t−1. The model
  adds the index. Both are fitted on the months whose outcome is known at t, with at least 60 of them.
- **Quantiles.** Quantile regressions at the 10th and 50th percentiles.
- **Pandemic months.** Any target window touching March 2020 to December 2021 is kept out of every fit. Scores are
  given without them, and RMSE also with them.
- **Tests.** Clark and West (2007) for the nested point forecasts, with Newey–West variance. Diebold–Mariano on the
  tick loss for the quantiles.

`results.py` collects the scores into `results/oos.csv` and `results/oos_subperiods.csv`, and writes the final design's
forecasts to `results/forecasts_final_*.csv`.

### Results, non-mining IMACEC (ratio to the benchmark: below 1 is better)

| Design | RMSE h=3 | h=6 | h=12 | Clark–West p | 10th pct. h=6 | Median h=6 |
|---|---|---|---|---|---|---|
| **Final: 11 indicators, four channels, equal weights** | **0.916** | **0.874** | **0.816** | 0.001 / 0.002 / 0.003 | 0.957 | 0.800 |
| Same, principal components within channels | 0.915 | 0.871 | 0.817 | 0.001 / 0.003 / 0.004 | 0.967 | 0.797 |
| Same, factor (ML) within channels | 0.923 | 0.886 | 0.823 | 0.002 / 0.004 / 0.006 | 0.998 | 0.830 |
| Same 11, one factor, no channels | 0.918 | 0.879 | 0.838 | 0.002 / 0.004 / 0.003 | 1.017 | 0.823 |
| IPSA drawdown instead of its real change | 0.916 | 0.882 | 0.831 | 0.001 / 0.003 / 0.004 | 0.976 | 0.811 |
| Survey by segment (four indicators) | 0.923 | 0.894 | 0.842 | 0.002 / 0.003 / 0.005 | 0.987 | 0.820 |
| Every candidate passing trend and coherence, composites included (18) | 0.920 | 0.883 | 0.818 | 0.001 / 0.003 / 0.004 | 0.978 | 0.812 |
| Starting point's type: principal components, nine indicators | 0.971 | 0.981 | 1.029 | 0.040 / 0.087 / 0.143 | 1.041 | 1.018 |
| Starting point's type: one factor (ML), nine indicators | 0.982 | 0.983 | 1.013 | 0.072 / 0.129 / 0.211 | 0.963 | 1.039 |
| One factor (ML) on 16 candidates before screening | 0.973 | 0.975 | 1.020 | 0.028 / 0.058 / 0.106 | 0.940 | 1.007 |

Total IMACEC, final design: 0.941 / 0.898 / 0.842 (p 0.004 / 0.005 / 0.004). The principal-components benchmark scores
0.990 / 1.006 / 1.041. With the pandemic months scored too, the final design is 0.922 / 0.905 / 0.904 for the
non-mining IMACEC.

**By channel** (non-mining, RMSE ratio at 3 / 6 / 12 months):

| Design | h=3 | h=6 | h=12 |
|---|---|---|---|
| Without monetary policy | 0.932 | 0.912 | 0.892 |
| Without credit | 0.934 | 0.907 | 0.874 |
| Without local markets | 0.914 | 0.866 | 0.802 |
| Without external conditions | 0.923 | 0.888 | 0.802 |
| Monetary policy alone | 0.987 | 1.012 | 1.020 |
| Credit alone (from 2008: fewer forecasts) | 0.896 | 0.832 | 0.771 |
| Local markets alone | 0.970 | 0.966 | 0.933 |
| External conditions alone | 0.977 | 0.996 | 1.065 |

Monetary policy and credit carry nearly all of the forecasting power. Leaving out local markets or external
conditions does not hurt and helps a little at 12 months. They stay because the index measures conditions; it is not
a forecasting model. Dropping them because of these scores would also fit the design to the test.

**By decade** (final design, non-mining):

| Origins | RMSE h=3 | h=6 | h=12 | Clark–West p |
|---|---|---|---|---|
| 2006–2015 | 0.856 | 0.762 | 0.717 | 0.006 / 0.003 / 0.002 |
| 2016–2026 (without the pandemic) | 0.967 | 1.013 | 1.002 | 0.027 / 0.088 / 0.115 |

The principal-components benchmark scores 1.008 / 1.054 / 1.081 in 2016–2026.

**The low tail.** The index does not reliably improve the 10th percentile (growth at risk). The final design scores
1.001 / 0.957 / 1.115 at 3 / 6 / 12 months, with Diebold–Mariano p ≥ 0.39. In-sample, the coefficient at the 10th
percentile is larger in magnitude than at the 90th at 3 and 6 months (−2.5 and −2.8 against −1.4 and −1.7). Out of
sample, about 200 forecasts are too few to pin down the tail.

**In-sample size.** One standard deviation tighter goes with annualized non-mining growth 2.2, 2.2 and 2.1 points lower
over the next 3, 6 and 12 months (HAC t from −5.3 to −7.1). For the total IMACEC it is 1.7 to 1.8 points lower.

**Against the Banco Central's local stress index** (2008–2026): correlation 0.64 for the index and 0.56 for the local
markets channel.

## Episodes

| Month | Index | Main channels |
|---|---|---|
| December 2008 | 3.7 | external 1.6, local 0.9, credit 0.8 |
| October 1998 | 2.7 | monetary policy 1.4, local 0.9 (no credit channel yet) |
| April 2020 | 2.0 | local 0.9, credit 0.8 |
| November 2022 | 1.9 | monetary policy 0.9, credit 0.5 |
| June 2004 (loosest) | −2.1 | credit −1.1, monetary policy −0.4 |

## Caveats

- **A search.** This was a specification search, done in stages:
  1. the starting point's type;
  2. one factor on sixteen candidates;
  3. four channels on the same sixteen;
  4. dropping trending spreads (fourteen);
  5. the rules above (eleven).

  The rules never look at activity, but they were written after the earlier stages' scores were seen. Every stage's
  scores are in `results/oos.csv`. The final design is not the best in every cell: leaving out local markets scores
  better, and the stage-four factor version, `v2_factor`, matches it.
- **The gains are uneven.** They come mostly from the global financial crisis. Since 2016 the index adds little to a
  forecast from recent growth.
- **Revisions.** The index is re-estimated with every new figure, so its history moves a little.
- **A thin credit channel.** It rests on a quarterly survey and one spread. A public corporate bond spread would
  strengthen it.

## Files

- `panel.py`: every candidate indicator, signed (`load()`).
- `screen.py`: the rules, writing `results/screen.csv`.
- `model.py`: one-factor model by EM on an unbalanced panel. The isotropic option gives probabilistic principal
  components.
- `build.py`: the index designs, the publication lags and the ragged edge.
- `evaluate.py`: the real-time forecasting exercise and its tests.
- `run_all.py`: runs the designs (`python run_all.py nonmining carry v3c_zavg ...`). It writes forecasts to `/tmp`.
- `results.py`: collects them into `results/`.
- `show.py`: prints `run_all.py`'s output as a table.

To reproduce, from this folder:

```bash
python -c "from panel import load; load().to_pickle('/tmp/fci_panel5.pkl')"
python run_all.py nonmining carry v3c_zavg paper_pca && python run_all.py total carry v3c_zavg paper_pca
python results.py
```
