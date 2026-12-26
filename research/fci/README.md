# A financial conditions index for Chile

The research behind the index on Mercados, Condiciones financieras (`chilelatido/site/fci.py`, rebuilt independently
in `measures/financial_conditions`). Written in December 2026: the index on December 25, the review of its weights,
of the Federal Reserve's and the IMF's variables, the comparison with the IMF's index and the TVP-FAVAR on December 26.

**In one paragraph.** Twelve indicators in four channels: monetary policy, bank credit, local markets and external
conditions. Each indicator is signed so that up means tighter and is measured in standard deviations. Indicators weigh
equally within their channel and the channels weigh equally in the index. It runs monthly from February 1997; credit
joins in September 2002. Rules that never look at activity picked the indicators from about fifty candidates,
including every variable of the Federal Reserve's and the IMF's indices that has a public Chilean counterpart. Equal
weights are not there for their forecasts: estimated weights either measure co-movement, which in Chile is market stress,
or the effect on activity, which Chilean data cannot pin down, and both rewrite the history as data arrive (below). A
factor model with time-varying weights (Koop and Korobilis 2014) gives nearly the same index (0.95), with weights that
drift with a tuning parameter, and forecasts a little worse. The
IMF's own index for Chile (April 2017 GFSR, January 1999 to June 2016) correlates 0.88 with this one. Each month since
2006, the index was re-estimated with only the data published by then. Over 2006–2026, without the pandemic months, it
cut the error of forecasts of the non-mining IMACEC's annualized growth by 8%, 11% and 17% at 3, 6 and 12 months
(Clark–West p ≤ 0.004). The benchmark is a forecast from recent growth alone. The gains concentrate in 2006–2015, the
decade of the global financial crisis. From 2016 the index improves the 3-month forecast a little and does not help at
6 or 12 months.

## The starting point

The starting point was an index of a common type: a principal-components factor on nine monthly indicators since 1992.
- local financial: credit growth, the policy rate and the peso's change;
- local risk: the 10-year less 90-day spread, the corporate–sovereign spread, IPSA volatility and the EMBIG;
- international: the VIX and the Chicago Fed's NFCI.

It also tried a factor model with time-varying parameters (Koop and Korobilis 2014), which gave nearly the same index
(see "The TVP-FAVAR"). That design has three problems for this site:
1. **Licensing.** The VIX and the NFCI are not in the public domain. The corporate–sovereign spread and IPSA volatility need data with
   no public source for the whole history: there are no public corporate bond yields in the BDE, and daily IPSA closes
   start in December 2020.
2. **A stress index.** A single common factor is dominated by market stress measures, which move together. Monetary
   policy then barely counts.
3. **No tested real-time content.** Rebuilt here with public stand-ins (the OFR index and the excess bond premium for
   the VIX and the NFCI, the peso's volatility for the IPSA's, the commercial lending spread for the corporate one), it
   barely helps forecast activity in real time (below).

## Data

Everything is public and comes through the site's pipeline.

| Source | Series |
|---|---|
| Banco Central de Chile (BDE) | TPM, EEE (expected TPM 23 months ahead, expected inflation 11 months ahead), BCU 10-year, 8-year PRC (1992–2002), BCP 5-year, mortgage rate (UF), bank lending survey (four segments, standards and spreads), IPSA (monthly average), CPI, observed dollar, multilateral exchange rate, nonperforming loans (financial soundness indicators), plus the candidates below |
| CMF | the IT NOW MSCI IPSA fund's daily value, which extends the IPSA past the BDE's last month (`chilelatido/cmf.py`) |
| Banco Central de Reserva del Perú | JP Morgan's EMBIG spreads (`data/bcrp/embig.csv`) |
| Federal Reserve Board | excess bond premium and GZ spread, monthly since 1973 (`data/global/ebp.csv`, public domain) |
| Office of Financial Research | financial stress index and its parts, daily since 2000 (`data/global/ofr_fsi.csv`, a US government work) |
| FRED (Federal Reserve) | broad dollar index (DTWEXBGS, and DTWEXB before 2006), 2-, 5- and 10-year Treasury yields, 10-year TIPS yield |
| US Treasury | the par yield curve's 5-year yield on the days FRED does not have yet (`data/treasury/`) |
| IMF | its financial conditions index for Chile, the data of the April 2017 GFSR's Figure 3.2 (`data/imf/fci_chile.csv`) |

Series added to the registry for this work:
- `prc_8y`: the 8-year PRC, which carries the long real rate back before the BCU starts in September 2002. The two meet
  without a jump (3.40% in August 2002, 3.55% in September).
- `onshore_spread_90d`: the onshore dollar spread, a candidate that failed the rules.
- December 26: `bcp_5y` (with FRED's `DGS5`) for the IMF's local-currency sovereign spread, `npl_ratio` and the
  survey's `bls_spread_*`, candidates from the Federal Reserve's lists that failed the rules.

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

The rules were not changed on December 26: the new candidates went through them as they were. Coherence is measured
against the final set (the table's figures for the December 25 set moved by a few hundredths when the sovereign spread
joined).

| Channel | Candidate | From | Trend R² | Coherence | Decision |
|---|---|---|---|---|---|
| Policy | TPM less the EEE's expected TPM in 23 months | 2001-09 | 0.28 | 0.92 | **kept** |
| Policy | Real TPM less the long real rate (PRC, then BCU) | 1997-02 | 0.03 | 0.92 | **kept** |
| Policy | Real TPM less the 10-year BCU only | 2002-09 | 0.20 | 0.92 | same as the kept one, shorter |
| Policy | Real TPM | 1997-02 | 0.15 | 0.82 | in the kept slope |
| Policy | TPM less the 2-year swap | 2005-01 | 0.17 | 0.93 | redundant with the policy gap, starts 2005 |
| Policy | 10-year BCP less the TPM (term spread) | 2004-07 | 0.14 | 0.97 | redundant with the policy gap, starts 2004 |
| Policy | TPM less the 90-day PDBC rate | 2001-08 | 0.05 | 0.18 | gaps: 205 of 304 months |
| Policy | Long real rate, change in 12 months | 1997-01 | 0.04 | 0.10 | not coherent |
| Policy | 10-year nominal rate, change in 12 months | 2005-07 | 0.01 | −0.13 | not coherent |
| Policy | 10-year real rate, change in 12 months | 2003-09 | 0.04 | 0.02 | not coherent |
| Credit | Lending standards, average of four segments (survey) | 2003-01 | 0.06 | 0.50 | **kept** |
| Credit | Lending standards by segment (four) | 2003-01 | ≤0.07 | 0.41–0.48 | same source as the average |
| Credit | Survey spread over the cost of funds, four segments | 2003-01 | 0.09 | 0.45 | same source (0.88 with the standards) |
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
| Credit | Nonperforming loans to total loans (quarterly) | 2001-01 | 0.08 | −0.07 | not coherent (follows the cycle with a lag), two quarters late |
| Local | EMBIG Chile (log) | 1999-05 | 0.00 | 0.46 | **kept** |
| Local | 5-year BCP less the 5-year Treasury (IMF's local-currency sovereign spread) | 2002-09 | 0.04 | 0.24 | **kept** (December 26) |
| Local | The same at 2 years | 2002-09 | 0.06 | 0.20 | same measure, the IMF's tenor kept |
| Local | The same at 10 years | 2004-07 | 0.05 | 0.24 | same measure, starts 2004 |
| Local | IPSA, real change in 12 months | 1997-01 | 0.00 | 0.39 | **kept** |
| Local | IPSA below its 12-month high | 1997-01 | 0.03 | 0.33 | same source as the real change, which is symmetric (booms and busts) |
| Local | Peso volatility (log), from the float in September 1999 | 1999-09 | 0.13 | 0.17 | **kept** |
| Local | Multilateral exchange rate, change in 12 months | 1997-01 | 0.00 | 0.29 | **kept** |
| Local | 10-year BCU realized volatility (log), MOVE's counterpart | 2002-10 | 0.00 | 0.18 | the 10-year BCU is already the long real rate (rule 4) |
| Local | 5-year and 2-year BCP realized volatility (log) | 2002-10 | ≤0.10 | 0.09, 0.10 | not coherent |
| Local | Bank deposit rate less swap, interbank less TPM (against local markets) | 2007-02, 2001-08 | ≤0.39 | 0.14, −0.03 | not coherent here either |
| Local | Banco Central's local stress index | 2007-12 | 0.01 | 0.38 | a composite of indicators already in |
| Local | House prices, real change in 12 months | 2003-01 | 0.06 | 0.23 | too late: its latest quarter is two quarters old |
| External | US excess bond premium | 1997-01 | 0.04 | 0.61 | **kept** |
| External | US GZ credit spread | 1997-01 | 0.13 | 0.55 | contains the excess bond premium |
| External | OFR financial stress index | 2000-01 | 0.11 | 0.57 | **kept** |
| External | OFR index: emerging markets, volatility | 2000-01 | ≤0.03 | 0.51–0.61 | parts of the OFR index |
| External | EMBIG emerging markets (log) | 1998-01 | 0.48 | 0.49 | trend |
| External | Broad dollar, change in 12 months | 1997-01 | 0.00 | 0.30 | **kept** |
| External | US 10-year yield, change in 12 months | 1997-01 | 0.07 | −0.28 | sign not clear, not coherent |
| External | US 10-year TIPS yield | 2003-01 | 0.07 | 0.03 | not coherent |

The credit channel is the thinnest. It has no long public series that passes: the lending spreads available before
2002 either trend or do not move with the survey, and the survey's price terms say what its standards say.

## What the Federal Reserve's and the IMF's indices use

December 26, 2026 (the user asked): every kind of variable in the Chicago Fed's NFCI (105 indicators: risk, credit and
leverage, a dynamic factor model), the Kansas City Fed's stress index (11 spreads and asset-price measures, principal
components), the St. Louis Fed's (18 rates, spreads and other indicators, principal components), the Cleveland Fed's
(discontinued in 2016), the Federal Reserve Board's FCI-G (seven variables weighted by their effect on GDP in FRB/US)
and the IMF's (the April 2017 GFSR's ten indicators, a time-varying factor model purged of industrial production and
inflation, and since the October 2018 GFSR eleven price-of-risk variables with fixed principal-components weights),
against what Chile publishes.

| Kind of variable | Used by | Chilean public counterpart | Result |
|---|---|---|---|
| Policy rate, real short rate | IMF (real 3-month rate), FCI-G (fed funds), NFCI | TPM, real TPM | in: the policy channel |
| Term spread | IMF, St. Louis, NFCI | 10-year BCP less TPM | redundant with the policy channel (0.97) |
| Long-term yield, level or change | FCI-G (10-year, mortgage rate), IMF 2017, NFCI | BCU and BCP 10-year, changes | not coherent: its sign depends on the episode |
| Money-market and interbank spreads (LIBOR–OIS, TED, commercial paper, repo) | IMF (interbank), Kansas City, St. Louis, NFCI | interbank less TPM, bank deposit rate less swap, TPM less PDBC | move with no channel: the Banco Central pins the interbank rate to the TPM |
| Sovereign dollar spread | IMF (EMBI), St. Louis (EMBI+) | EMBIG Chile | in |
| Sovereign local-currency spread | IMF | 5-year BCP less 5-year Treasury | **added** |
| Corporate bond spreads (Aaa, Baa, high yield, CEMBI, ICE OAS) | IMF, Kansas City, St. Louis, NFCI, FCI-G (BBB yield) | none public: Chile's corporate bond indices are private and the CEMBI is JP Morgan's | not available |
| Equity prices | IMF (price-to-book), FCI-G, NFCI | IPSA, real change | in |
| Equity volatility (VIX), the stock–bond correlation, bank stocks | IMF, Kansas City, St. Louis, NFCI | daily IPSA closes are public only from 2020, no public bank index | not available |
| Bond volatility (MOVE, swaptions) | St. Louis, NFCI | 10-year BCU realized volatility | rule 4; the 5- and 2-year BCP's are not coherent |
| Exchange rate | IMF (debt-weighted), FCI-G and NFCI (dollar) | multilateral rate, peso volatility | in |
| House prices | IMF, FCI-G, NFCI | the Banco Central's IPV, real | coherent but two quarters late |
| Lending standards survey | IMF (where available), NFCI (SLOOS) | the Banco Central's survey | in |
| Survey price terms | NFCI (SLOOS spreads) | the same survey's spreads over the cost of funds | same source, 0.88 with the standards |
| Loan rate spreads | NFCI, IMF's 2016 index for Chile | mortgage rate less BCU (in), commercial and consumer rates less interbank | the consumer spread trends, the commercial one is not coherent |
| Delinquencies | NFCI, IMF's 2016 index for Chile | nonperforming loans to total loans | not coherent: they follow the cycle with a lag |
| Credit growth, leverage, issuance | NFCI, IMF 2017 | real bank credit | follows activity, and the IMF's current index leaves quantities out (vulnerabilities are on Riesgos) |
| Breakeven inflation | St. Louis | 10-year BCP less BCU | an inflation expectation, not a financial condition |
| Global risk (VIX, MOVE, emerging spreads, dollar) | all | OFR stress index (which contains them), excess bond premium, broad dollar | in |

What Chile lacks most, against these indices, is a public corporate bond spread and a long daily equity series.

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

## Why equal weights

The question (December 26): equal weights won the forecasting comparison by a little, which is not enough reason to
use them. The reasons below do not rest on forecasts. `weights.py` reproduces every number, on the final twelve
indicators, and writes `results/weights_by_window.csv` and `results/weights_versions.csv`.

Estimated weights come in two kinds, and neither works with Chile's data.

**1. Co-movement weights** (the NFCI, the Kansas City and St. Louis indices, the IMF's). A factor model weighs each
indicator by how much it moves with the rest. In Chile what moves together is market stress, and monetary policy often
moves the other way (the TPM was cut in the stress of 2008–09 and 2020). The weights also move as data arrive, which
rewrites the index's past. Share of the weights by channel, estimated with the data up to each year:

| Data to | ML factor: policy | credit | local | external | largest single weight | PPCA: policy | credit | local | external |
|---|---|---|---|---|---|---|---|---|---|
| 2008 | 4% | 15% | 30% | 50% | OFR index 31% | 16% | 16% | 40% | 27% |
| 2011 | 3% | 8% | 28% | 61% | OFR index 41% | 15% | 17% | 39% | 29% |
| 2014 | 7% | 16% | 45% | 33% | EMBIG 26% | 17% | 18% | 39% | 27% |
| 2019 | 10% | 20% | 44% | 26% | EMBIG 22% | 17% | 19% | 39% | 26% |
| 2026 | 5% | 17% | 53% | 26% | EMBIG 33% | 13% | 19% | 40% | 28% |

The maximum-likelihood factor turns the index into a stress index whose composition swings: the external channel goes
from 61% to 26% of the weight. Probabilistic principal components (one noise variance for all indicators) are stable,
but their weights mostly reflect how many indicators each channel has, and the index they give correlates 0.982 with
the equal-weight one: nothing is gained.

**2. Impact weights** (the Board's FCI-G, Goldman Sachs's). The right idea: weigh each variable by its effect on
activity. The FCI-G takes the effects from FRB/US, a structural model. Chile has no public model with those effects,
so they would have to be estimated from the same thirty years of data. Regressing non-mining growth over the next 12
months on the four channels together (with recent growth as controls, January 2003 on, pandemic windows out):

| Sample | Policy | Credit | Local | External |
|---|---|---|---|---|
| 2003–2019 | −1.48 (t −2.3) | −0.82 (t −1.4) | −0.97 (t −1.9) | +0.21 (t +0.6) |
| 2003–2026 | −0.54 (t −1.8) | −1.33 (t −3.8) | −0.87 (t −1.9) | +0.23 (t +0.9) |

Points of annualized growth per standard deviation. The external channel gets the wrong sign, and policy's effect
falls by two thirds when seven years are added. As weights (negatives set to zero), with the data up to each year:
policy 20% to 40%, credit 12% to 49%, external 25% with data to 2008 and zero from 2011 on.

**3. Revisions.** With equal weights the past moves only through the standardization. The history as estimated with
data to 2011 against the same months today: equal weights change by 0.28 standard deviations on average (at most 0.62,
correlation 0.996), the maximum-likelihood factor by 0.38 (at most 1.32, correlation 0.946).

**4. Equal channels do not depend on how many series exist.** With weights by indicator, a channel's weight grows with
the number of public series it happens to have. Chile publishes many market series and few credit ones.

**Within channels** the question is smaller: indicators of one channel measure the same thing. Principal components
within each channel (channels still equal) give an index that correlates 0.997 with this one, forecasts a little
better at 6 and 12 months (0.882 and 0.822 against 0.889 and 0.831, below) and keeps stable weights within the policy,
credit and external channels. Its local-market weights are near equal (from 13% for the peso's volatility to 24% for
the EMBIG). Plain averages were kept: the same index without an estimation step, and a rebuild in plain pandas.

**Others' practice.** The IMF replaced its time-varying factor weights with fixed principal-components weights in
October 2018 for tractability and parameter stability (GFSR October 2018, Online Annex 1.1). The Board's note on the
FCI-G says factor weights do not necessarily have an economic interpretation (Ajello and others, FEDS Notes, June 2023).
Arrigoni, Bobasu and Venditti (2022, IMF Economic Review 70: 668–697) find that equal-weight indices do at least as well
as principal-components and time-varying-parameter ones at the growth tail and at predicting crises, in 18 economies.

## The TVP-FAVAR

The question (December 26): what about the starting point's third method, the factor model with time-varying parameters
of Koop and Korobilis (2014)? `tvp_favar.py` estimates it on the final twelve indicators as the starting point specified
it: x_t = λʸ_t y_t + λᶠ_t f_t + v_t, with y_t the month's inflation and IMACEC growth, a time-varying VAR on [y_t, f_t]
(three lags), loadings and VAR coefficients as random walks with Koop and Korobilis's forgetting factor (0.99) and EWMA
variances (decay 0.96), started from principal components, and the filtered factor (each month uses data to that
month). The Kalman filter takes the unbalanced panel as it is. Results in `results/tvp_*.csv`.

**1. It is nearly the same index.**

| | With equal weights | 12-month changes | With the IMF's index | 12-month changes |
|---|---|---|---|---|
| TVP-FAVAR | 0.949 | 0.963 | 0.924 | 0.899 |
| without the purge | 0.948 | 0.961 | 0.923 | 0.896 |
| purged of 12-month inflation and growth | 0.953 | 0.961 | 0.922 | 0.895 |
| its start, principal components | 0.982 | 0.988 | 0.913 | 0.900 |
| equal weights | 1 | 1 | 0.876 | 0.872 |

Purging inflation and growth changes nothing (0.998 with and without), as the starting point found for the Hatzius
et al. (2010) defactoring. One to six lags and forgetting factors from 0.98 to 0.995 move the index by less than 0.001 in
correlation, an EWMA decay of 0.99 a little more (0.995).

**2. Its time variation is in the weights, and it is a setting.** The loadings, the starting point's "time varying
eigenvectors", move little for the main indicators since 2005 (EMBIG 0.75 to 1.12, lending standards 0.61 to 0.82, the
IPSA 0.64 to 0.89), as the starting point found. But the filter weighs each indicator by its loading over its recent
residual variance, and with a two-year memory (decay 0.96) those weights swing:

| Monetary policy's share of the weight | Decay 0.96 (Koop and Korobilis) | Decay 0.99 |
|---|---|---|
| December 2008 | 29% | 11% |
| November 2022 (TPM 11.25%) | 3% | 12% |
| November 2026 | 2% | 8% |
| Range since 2005 | 1% to 31% | 6% to 13% |
| Months below 10% | 53% | 33% |

The two settings give the same index (0.995): the swings carry no information about conditions. What both share is the
factor model's weighting: monetary policy averages 10% of the weight, local markets 45%. An indicator that breaks from
the others is read as noise and loses weight, which is when it carries news. In November 2022, with the TPM at 11.25%,
the TVP-FAVAR read 1.18 standard deviations (92nd percentile of its history), equal weights 1.91 (97th), 0.94 of it from
the policy channel. In November 2026 the external channel had 55% of the weight (the OFR index 24%, the excess bond
premium 18%, the dollar 13%) and policy 2%.

**3. No more stable history.** The history as estimated with data to 2011, 2016 and 2021 against today: mean changes
0.25, 0.12 and 0.08 standard deviations (at most 0.57, 0.48 and 0.31), against 0.28, 0.10 and 0.10 (at most 0.62, 0.29
and 0.22) with equal weights. Filtering does not stop revisions: the standardization and the principal components it
starts from are estimated on the whole window.

**4. Forecasts a little worse.** Same real-time exercise and ragged edge as below, non-mining IMACEC, ratio to the
benchmark (below 1 is better):

| | 3 months | 6 months | 12 months |
|---|---|---|---|
| Equal weights (the index) | 0.925 | 0.889 | 0.831 |
| TVP-FAVAR | 0.930 | 0.901 | 0.872 |
| Its start, principal components | 0.926 | 0.890 | 0.845 |
| One factor, maximum likelihood | 0.961 | 0.958 | 0.958 |

Total IMACEC: 0.951, 0.923 and 0.894 against 0.946, 0.906 and 0.851. The TVP-FAVAR does better in 2006–2015 at 3 and 6
months (0.838 and 0.744 against 0.860 and 0.768) and worse in 2016–2026 (1.005, 1.085 and 1.113 against 0.980, 1.037 and
1.043). The time variation costs accuracy against its own static start at 6 and 12 months.

**5. Closer to the IMF's index, for the weighting, not the time variation.** The IMF's index is itself a TVP-FAVAR, and
this one correlates 0.92 with it, but its static start already gets 0.91 and the maximum-likelihood factor 0.95.

So the TVP-FAVAR is a more elaborate route to the factor model's index, with weights that drift with a tuning
parameter. Equal weights stay.

## Against the IMF's index

The IMF published financial conditions indices for 43 economies in its April 2017 Global Financial Stability Report
(chapter 3), and the data of Figure 3.2 include Chile's, monthly from January 1999 to June 2016 (`data/imf/fci_chile.csv`,
read once by `scripts/pull_imf.py`; IMF data may be republished with the IMF cited). Its method: a factor model with
time-varying parameters (Koop and Korobilis 2014) on ten kinds of indicators (corporate, term, interbank and sovereign
spreads, the change in long-term rates, equity and house price returns, equity volatility, the financial sector's share
and credit growth), purged of industrial production growth and inflation, the exchange rate left out. Higher is tighter.

| | Levels | 12-month changes |
|---|---|---|
| This index (equal weights) | 0.876 | 0.872 |
| The same twelve, one ML factor | 0.953 | 0.934 |
| The same twelve, PPCA | 0.913 | 0.900 |

Correlations over the 209 months in common. A factor version of this index tracks the IMF's more closely because both
weigh co-movement: the gap is mostly monetary policy, which the IMF's design keeps out. Where they differ: the IMF's
peaks in January 2009 at 4.7 standard deviations, this one in December 2008 at 3.8, and the IMF's is tighter in
2015–16 (1.9 in January 2016 against 1.1). On the site it is the chart's second view, Frente al FMI.

The IMF's other indices for Chile are not published as data: the 2016 Article IV's (Country Report 16/376, annex I: 42
variables, a time-varying factor model purged of IMACEC growth, inflation, the real exchange rate and the TPM, positive
meaning loose), Brandão-Marques and Pérez Ruiz (2017, WP/17/218, the six largest Latin American economies) and the
GFSR's index since October 2018 (quarterly, shown only as regional averages).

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
| **Final: 12 indicators, four channels, equal weights** | **0.925** | **0.889** | **0.831** | 0.002 / 0.003 / 0.004 | 0.987 | 0.813 |
| The 11 of December 25 (without the sovereign spread) | 0.916 | 0.874 | 0.816 | 0.001 / 0.002 / 0.003 | 0.957 | 0.800 |
| Final plus the 10-year BCU's volatility (13) | 0.932 | 0.900 | 0.843 | 0.002 / 0.004 / 0.005 | 1.014 | 0.825 |
| Same 12, principal components within channels | 0.922 | 0.882 | 0.822 | 0.002 / 0.004 / 0.005 | 0.996 | 0.808 |
| Same 12, one factor (PPCA), no channels | 0.926 | 0.890 | 0.845 | 0.003 / 0.005 / 0.005 | 1.016 | 0.834 |
| Same 12, one factor (ML), no channels | 0.961 | 0.958 | 0.958 | 0.006 / 0.024 / 0.038 | 1.068 | 0.950 |
| 11, principal components within channels | 0.915 | 0.871 | 0.817 | 0.001 / 0.003 / 0.004 | 0.967 | 0.797 |
| 11, IPSA drawdown instead of its real change | 0.916 | 0.882 | 0.831 | 0.001 / 0.003 / 0.004 | 0.976 | 0.811 |
| 11, survey by segment (four indicators) | 0.923 | 0.894 | 0.842 | 0.002 / 0.003 / 0.005 | 0.987 | 0.820 |
| Every candidate passing trend and coherence on December 25, composites included (18) | 0.920 | 0.883 | 0.818 | 0.001 / 0.003 / 0.004 | 0.978 | 0.812 |
| Starting point's type: principal components, nine indicators | 0.971 | 0.981 | 1.029 | 0.040 / 0.087 / 0.143 | 1.041 | 1.018 |
| Starting point's type: one factor (ML), nine indicators | 0.982 | 0.983 | 1.013 | 0.072 / 0.129 / 0.211 | 0.963 | 1.039 |
| One factor (ML) on 16 candidates before screening | 0.973 | 0.975 | 1.020 | 0.028 / 0.058 / 0.106 | 0.940 | 1.007 |

Total IMACEC, final design: 0.946 / 0.906 / 0.851 (p 0.005 / 0.008 / 0.007). The principal-components benchmark scores
0.990 / 1.006 / 1.041. With the pandemic months scored too, the final design is 0.926 / 0.910 / 0.910 for the
non-mining IMACEC.

The sovereign spread costs about a point and a half of the forecasting gain. It stays: it passes the rules, which
never look at activity, and choosing indicators by these scores would fit the design to the test (the same reason the
local markets channel stays, below).

**By channel** (final design, non-mining, RMSE ratio at 3 / 6 / 12 months):

| Design | h=3 | h=6 | h=12 |
|---|---|---|---|
| Without monetary policy | 0.943 | 0.930 | 0.912 |
| Without credit | 0.945 | 0.925 | 0.892 |
| Without local markets | 0.914 | 0.866 | 0.802 |
| Without external conditions | 0.935 | 0.907 | 0.820 |

Monetary policy and credit carry nearly all of the forecasting power. Leaving out local markets or external
conditions does not hurt and helps a little at 12 months. They stay because the index measures conditions; it is not
a forecasting model. Dropping them because of these scores would also fit the design to the test.

**By decade** (final design, non-mining):

| Origins | RMSE h=3 | h=6 | h=12 | Clark–West p |
|---|---|---|---|---|
| 2006–2015 | 0.860 | 0.768 | 0.715 | 0.006 / 0.004 / 0.003 |
| 2016–2026 (without the pandemic) | 0.980 | 1.037 | 1.043 | 0.046 / 0.132 / 0.173 |

The December 25 set scored 0.967 / 1.013 / 1.002 in 2016–2026. The principal-components benchmark scores 1.008 /
1.054 / 1.081.

**The low tail.** The index does not reliably improve the 10th percentile (growth at risk): the final design scores
1.024 / 0.987 / 1.132 at 3 / 6 / 12 months, with Diebold–Mariano p ≥ 0.47. Out of sample, about 200 forecasts are too
few to pin down the tail.

**In-sample size** (final design). One standard deviation tighter goes with annualized non-mining growth 2.1, 2.1 and
2.0 points lower over the next 3, 6 and 12 months (HAC t from −5.2 to −7.0). For the total IMACEC it is 1.6 to 1.8
points lower.

**Against the Banco Central's local stress index** (2008–2026, December 25 set): correlation 0.64 for the index and
0.56 for the local markets channel.

## Episodes

As the site computes them on December 26, 2026:

| Month | Index | Main channels |
|---|---|---|
| December 2008 | 3.8 | external 1.6, local 1.0, credit 0.8 |
| October 1998 | 2.8 | monetary policy 1.4, local 1.0 (no credit channel yet) |
| November 2022 | 1.9 | monetary policy 0.9, credit 0.5 |
| April 2020 | 1.8 | credit 0.8, local 0.7 |
| June 2004 (loosest) | −2.2 | credit −1.1, local −0.5, monetary policy −0.4 |

## Caveats

- **A search.** This was a specification search, done in stages:
  1. the starting point's type;
  2. one factor on sixteen candidates;
  3. four channels on the same sixteen;
  4. dropping trending spreads (fourteen);
  5. the rules above (eleven);
  6. the Federal Reserve's and the IMF's variables through the same rules (twelve).

  The rules never look at activity, but they were written after the earlier stages' scores were seen. Every stage's
  scores are in `results/oos.csv`. The final design is not the best in every cell: leaving out local markets scores
  better, and so did the December 25 set.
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
- `run_all.py`: runs the designs (`python run_all.py nonmining carry v4_zavg ...`). It writes forecasts to `/tmp`.
- `results.py`: collects them into `results/`.
- `weights.py`: the estimated weights by window, the impact regressions, the revisions and the agreement with the
  IMF's index (`results/weights_by_window.csv`, `results/weights_versions.csv`).
- `tvp_favar.py`: the TVP-FAVAR of Koop and Korobilis (2014) on the final twelve, against equal weights
  (`results/tvp_*.csv`), and `realtime()` for its histories in the real-time exercise.
- `show.py`: prints `run_all.py`'s output as a table.

To reproduce, from this folder:

```bash
python -c "from panel import load; load().to_pickle('/tmp/fci_panel.pkl')"
python screen.py /tmp/fci_panel.pkl
python run_all.py nonmining carry v4_zavg paper_pca && python run_all.py total carry v4_zavg paper_pca
python results.py
python weights.py /tmp/fci_panel.pkl
python tvp_favar.py /tmp/fci_panel.pkl
```

The TVP-FAVAR's real-time forecasts (rows `tvp_favar` and `tvp_nopurge` in `results/oos.csv`) come from
`realtime()` passed to `evaluate.run`, saved as `/tmp/fc2_<target>_carry_tvp_favar_<h>.pkl` before `results.py`.
