# Building an Econ Vitals for Chile

December 22, 2026. Exported from the ChileVitals planning doc.

## Bottom line

One person with AI coding agents can build a Chilean Econvitals, and parts of it are easier than the U.S. original. One free API, the Banco Central’s BDE, covers most series. The Banco Central also publishes the consensus forecasts that Furman has to scrape.

- **Start from Furman’s code.** His replication repository is CC0. Keep its layout and swap FRED for BDE and INE readers.
- **Rewrite the front page for Chile.** Use four Chilean questions: is inflation returning to 3%, how deep is the labor slump, is activity bottoming, and how far will the Banco Central go. Show non-mining measures first.
- **Build what the U.S. site cannot.** A surprise index scored against published survey medians, activity from tax records, and a board-communication score checked against named votes.
- **Plan for the hard parts.** Rolling-quarter labor data, revisions with no vintage archive, two CPI histories and mining noise. Archive every data pull from day one.
- **Cost and time.** The data are free except intraday market quotes. My estimate is a private beta in about two months part-time, with house measures over the following four months.

## What Econvitals is

Econvitals is Jason Furman’s free dashboard of the U.S. economy, public since October 2026 and built almost entirely with AI coding agents. Most of it charts agency numbers. About 40 measures are its own, and nearly all of them have public code that is rerun and checked against the site every night.

Furman built it with Claude, with OpenAI’s Codex doing some cross-checking ([Axios, Oct 23 2026](https://axios.com/2026/10/23/ai-economic-research-analysis)). By his account the system is about 500,000 lines of code he has never read, and two Harvard College students now help ([About](https://econvitals.org/about/)).

| Layer | What it holds |
| --- | --- |
| Front page | 12 headline tiles; “The Economy in Four Questions” (is inflation returning to 2%, is the labor market weakening, is demand too strong or weak, why have long rates risen); a 2×2 of activity and inflation, each read against history and against forecasts; compact tables for GDP, labor, wages, inflation, markets, the Fed, other indicators and an international table of 10 economies |
| Section pages | GDP, Labor, Inflation, Financial, Fiscal, Other, International (no Chile) |
| Tools (15) | Fedspeak Tracker, GDP Trackers, Taylor Rule, Interest Rate Decomposer, Economy vs. Trend, Recession Explorer, Risk Monitor, AI Monitor, two fiscal explorers, an FRB/US macro simulator, What Forecasters Expect and others |
| Briefings | Morning Note, Daily Economic Briefing, weekly and monthly notes, flash emails on major releases, AI-written blogs, Furman’s own posts with replication packages; an X account that posts releases automatically |
| Code | [github.com/econvitals/replication](https://github.com/econvitals/replication), CC0: one folder per house measure (`replicate.py`, `check.json`, README), shared data readers in `common/`, and the track record of every nowcast |

The house measures worth copying for Chile ([Methods](https://econvitals.org/methods/)):

- **Composite activity and inflation indicators.** Fourteen series, each a robust z-score against its own history since 2013 (median, 1.4826 × MAD, capped at 4), averaged by theme. A second version scores first prints against the consensus, weighted by each release’s past effect on the 2-year yield. Readings fade with a half-life of about a month; rebuilt every Friday.
- **Ecumenical underlying inflation.** Seven inflation measures (headline, core and five underlying cuts), each shifted by its long-run gap to headline PCE, at 3-, 6- and 12-month horizons; the reading is the median of the 21 numbers.
- **Nowcasts.** A CPI estimate built from 49 components; a PCE estimate that maps CPI, PPI and import prices through BEA’s own source map (core error about 5 bp a month); a bottom-up GDP estimate from BEA’s monthly source data; and a composite blending it with GDPNow, the New York Fed nowcast and the Street median, with fixed weights by days to release.
- **Fedspeak score.** An LLM reads every FOMC document three times under a frozen rubric, with author and date removed, scoring −3 (dovish) to +3 (hawkish). A second model rereads when the three reads disagree.
- **Underlying unit labor costs.** Five wage gauges, each shifted into PCE-equivalent units and averaged, less productivity growth above its 2007–2019 trend.

Inputs come straight from BEA, BLS, Census, Treasury and the Fed, plus CME FedWatch, Kalshi, GDPNow, the New York Fed nowcast and Yahoo Finance. Consensus forecasts are scraped from the Nasdaq economic calendar, which keeps no public archive, so outsiders cannot rebuild the surprise half ([composite README](https://github.com/econvitals/replication/tree/main/measures/composite-indicators)).

## Indicator map

Almost every Econvitals block has a Chilean counterpart, and most of them come through one free API, the Banco Central’s BDE. The real gaps are a monthly payroll count, a public GDP nowcast and market-priced policy odds. Each gap is an opening for a house measure.

**Activity**

| Econvitals (U.S.) | Chile counterpart | Publisher and timing | Route |
| --- | --- | --- | --- |
| Real GDP, q/q annualized | Quarterly GDP, seasonally adjusted; non-mining GDP | BCCh, about the 18th of the second month after the quarter (March for the fourth quarter) ([calendar](https://www.bcentral.cl/web/banco-central/calendario-estadistico)) | BDE API |
| No monthly U.S. twin | [IMACEC](https://www.bcentral.cl/contenido/-/detalle/prensa/nota-de-prensa/imacec-octubre-2026) and non-mining IMACEC, original and s.a. | BCCh, first business days of month t+2, 08:30 | BDE API |
| GDPNow, NY Fed nowcast | No official nowcast; EEE median for the quarter | BCCh survey, monthly | BDE, PDF |
| Retail control group, real PCE | [Daily retail sales from e-receipts (IVDCM)](https://www.bcentral.cl/en/areas/estadisticas/estadisticas-experimentales/ivdcm); INE commerce indices | BCCh experimental, the 23rd for the prior month; INE end of month t+1 | BDE, INE files |
| Industrial production | INE sectoral indices: manufacturing, mining, utilities | INE, end of month t+1, the day before IMACEC | INE files |
| Core capex orders | Capital-goods imports, weekly | [BCCh weekly indicators (ICS)](https://si3.bcentral.cl/webcoyunturasemanal/secure/main.aspx) | Web page |
| No U.S. twin | [Sales by firm size (IVE)](https://www.bcentral.cl/en/areas/estadisticas/estadisticas-experimentales/ive) from F29 tax returns; [firm entry and exit (IDE)](https://www.bcentral.cl/en/web/banco-central/areas/estadisticas/estadisticas-experimentales/ide) | BCCh experimental, the 10th and the 5th | BDE |
| Housing starts, house prices | INE building permits; BCCh house price index (IPV) | INE monthly; BCCh quarterly | INE files, BDE |
| ISM / PMI | [IMCE business confidence](https://portalinnova.cl/confianza-empresarial-se-situo-en-terreno-pesimista-en-noviembre-pese-a-mejores-perspectivas-para-la-economia/) (UAI–ICARE) | Monthly, first days of month t+1 | PDF, press |
| UMich sentiment | [IPEC consumer perceptions](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EXP_ECO/MN_EXP_EC11/EXE_IPEC_01_M2/637846595284693774) (GfK) | Monthly | BDE |

**Labor**

| Econvitals (U.S.) | Chile counterpart | Publisher and timing | Route |
| --- | --- | --- | --- |
| Payrolls | Formal salaried jobs from administrative records: [unemployment-insurance contributors](https://www.spensiones.cl/portal/institucional/594/w3-article-17029.html); INE’s [formal employment monitor](https://www.ine.gob.cl/estadisticas-experimentales/monitor-de-empleo-formal-rraa) | Superintendencia de Pensiones, monthly; INE experimental | PDF, Excel |
| Unemployment rate | [ENE](https://www.ine.gob.cl/sala-de-prensa/prensa/general/noticia/2026/10/29/la-tasa-de-desocupaci%C3%B3n-nacional-fue-9-8-en-el-trimestre-julio-septiembre-de-2026) rate, rolling three months, plus INE’s s.a. rate | INE, last days of the month after the quarter | INE files, BDE |
| JOLTS openings | Internet job-ads index (IALI) | BCCh, around the 7th to 9th | BDE |
| Hourly earnings, ECI | [IR-ICL](https://www.ine.gob.cl/sala-de-prensa/prensa/general/noticia/2025/12/30/instituto-nacional-de-estad%C3%ADsticas-publica-agenda-estad%C3%ADstica-2026) wage and labor-cost indices | INE, monthly | INE files |

**Prices and expectations**

| Econvitals (U.S.) | Chile counterpart | Publisher and timing | Route |
| --- | --- | --- | --- |
| CPI, core CPI | IPC, 2023 basket; [core “sin volátiles” and other cuts](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_PRECIOS/MN_CAP_PRECIOS/IPC_BS_23_VAR_M/638415283647330892) | INE, early in month t+1 at 08:00 (November 2026 CPI: [Dec 7](https://www.emol.com/noticias/Economia/2026/12/07/1219261/ipc-noviembre-2026.html)) | BDE, INE |
| CPI component detail | [Anonymized price microdata](https://www.ine.gob.cl/estadisticas-por-tema/precios-e-inflacion/indice-de-precios-al-consumidor) by outlet and variety, Jan 2024 to Aug 2026 | INE, CSV in a 5.7 MB zip | Download |
| PPI | IPP producer prices | INE, monthly | INE files |
| UMich, Cleveland Fed expectations | EEE (11 and 23 months ahead); [EOF](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EXP_ECO/MN_EXP_EC11/EXE_EOF_1/637680847754215978) (12 and 13–24 months); IMCE firms (12 months); EDEP firm survey | BCCh surveys; UAI–ICARE | BDE, PDF |
| Breakevens, TIPS | Nominal BCP/BTP against UF-indexed BCU/BTU secondary-market yields | BCCh, daily | BDE |

**Policy and markets**

| Econvitals (U.S.) | Chile counterpart | Publisher and timing | Route |
| --- | --- | --- | --- |
| Fed funds target | TPM, decided at [8 meetings a year](https://www.bcentral.cl/web/banco-central/areas/monetary-politics/monetary-policy-meeting-rpm) | BCCh | BDE |
| CME and Kalshi odds | [SPC swap rates](https://si3.bcentral.cl/siete/ES/Siete/Canasta?idCanasta=7V1UL2859) plus the EOF median TPM path | BCCh | BDE |
| 10-year decomposition | 10-year nominal yield = UF yield + inflation compensation | BCCh, daily | BDE |
| Dollar | Dólar observado; multilateral index | BCCh, daily | BDE |
| Commodities | [LME refined copper](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EI/MN_EI11/EI_PROD_BAS_DIARIO/638358101053598187), oil | BCCh, daily | BDE; vendor for intraday |
| S&P 500 | IPSA, run by [MSCI since Sep 1, 2026](https://www.valoraanalitik.com/msci-comenzara-a-administrar-los-indices-bursatiles-de-la-bolsa-de-santiago-como-parte-de-la-integracion-regional/) | Bolsa de Santiago (nuam) | Vendor feed |
| Credit spreads, NFCI | Bank lending rates by loan type and loan stocks, weekly; [bank delinquency](https://www.cmfchile.cl/portal/prensa/625/w4-article-114516.html) | BCCh ICS; CMF monthly | Web, Excel |

**External, fiscal and text**

| Econvitals (U.S.) | Chile counterpart | Publisher and timing | Route |
| --- | --- | --- | --- |
| Trade, current account | Weekly trade balance with copper exports and imports by use; quarterly balance of payments | BCCh | ICS page, BDE |
| Fiscal | [Central-government budget execution](https://www.dipres.gob.cl/597/articles-437470_doc_pdf_reporte.pdf) | DIPRES, end of month t+1 | Excel, PDF |
| Fedspeak | [RPM statements with named votes](https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-diciembre-2026), minutes six business days later, IPoM and IEF, board speeches | BCCh | Web, PDF |
| No U.S. block | Uncertainty: BCCh’s [daily X-based index](https://www.bcentral.cl/contenido/-/detalle/documento-de-trabajo-n-883); Clapes UC’s [monthly press index](https://chocale.cl/2026/12/incertidumbre-economica-noviembre/) | BCCh; Clapes UC | Web, PDF |
| No U.S. block | [Actual electricity generation by plant](https://si3.bcentral.cl/Bdemovil/BDE/Series/MOV_BD_IS3) | Coordinador Eléctrico Nacional | Portal download |

Everything above is free except intraday market quotes and licensed consensus polls (Bloomberg, Reuters).

## Data access

One free token covers most of the build: the Banco Central’s BDE API serves its own series plus INE’s CPI and unemployment. The rest is file downloads and light scraping. Only market data costs money.

| Source | What you get | How to get it | Limits and terms |
| --- | --- | --- | --- |
| [BCCh BDE API](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/ayuda_soporte.html) | National accounts, IMACEC, CPI and core cuts, rates, FX, copper, swaps, EEE and EOF medians, IPEC, experimental statistics | Free BDE account, enable the API once, copy the token from “Mi Cuenta”; REST `GetSeries` and `SearchSeries`; Python [`bcchapi`](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/documentacion.html) | Token valid one year, renewable; 5 distinct series per second, no daily cap; reuse allowed with credit to the BCCh and a note that transformations are yours |
| BCCh web pages | ICS weekly tables, survey PDFs, RPM statements and minutes, IPoM, release calendar | HTML and PDF scraping | Public |
| INE | CPI microdata, ENE files, sectoral indices, IR-ICL, IPP; [INE.Stat](https://stat.ine.cl/) exports labor data as xls, csv or SDMX | File downloads; no documented data API found | Open-data license; microdata omit products covered by statistical secrecy |
| [SDDS Plus page](https://si3.bcentral.cl/estadisticas/diario1/aplicaciones/NSDP/nsdp.html) | SDMX files for headline BCCh, INE and DIPRES series | Machine-readable links | Headline series only |
| Superintendencia de Pensiones | Unemployment-insurance contributors by contract type | Monthly PDF and Excel reports | Public |
| DIPRES, CMF | Central-government execution; bank loans and delinquency | Monthly Excel and PDF | Public |
| Coordinador Eléctrico Nacional | Actual generation by plant | Public operations portal | Public |
| Private surveys | IMCE (UAI–ICARE), IPEC (GfK, also in BDE), Clapes UC uncertainty | PDF and press releases | Check reuse terms before republishing |
| Market data | Intraday CLP, IPSA, copper futures, CDS and EMBI spreads | Vendor feed, or delayed free quotes | Republication needs a license |

First afternoon of work:

1. Open a BDE account, enable the API and store the token as a secret.
2. Call `SearchSeries` for DAILY, MONTHLY, QUARTERLY and ANNUAL, and save the whole catalog (code, titles, first and last observation, last update) as your series registry.
3. Seed the registry with the codes the BCCh documents: UF `F073.UFF.PRE.Z.D`, observed dollar `F073.TCO.PRE.Z.D`, TPM `F022.TPM.TIN.D001.NO.Z.D`, CPI 2023 basket `F074.IPC.VAR.Z.EP23.C.M`, IMACEC `F032.IMC.IND.Z.Z.EP18.Z.Z.0.M`, quarterly GDP `F032.PIB.FLU.R.CLP.EP18.Z.Z.0.T`. Confirm the national-accounts reference year in the catalog.
4. Write every pull to a dated file before transforming anything. That archive becomes your vintage history.

```python
import os, bcchapi
siete = bcchapi.Siete(token=os.environ["BCCHAPI_TOKEN"])
df = siete.cuadro(
    series=["F073.TCO.PRE.Z.D", "F022.TPM.TIN.D001.NO.Z.D"],
    nombres=["usd", "tpm"],
    desde="2013-01-01",
)
```

## Design and methodology

Keep Furman’s skeleton of tiles, four questions and an activity-and-inflation 2×2, but rewrite the questions and indicators for Chile. Use the Banco Central’s own surveys as the consensus. Chile’s four questions, with readings as of December 22, 2026:

| Question | Latest reading | What to show |
| --- | --- | --- |
| Is inflation returning to 3%? | CPI 4.8% y/y in November; core (sin volátiles) 3.4%; the BCCh expects about 5% for some months and 3% by mid-2028 ([IPoM summary](https://www.bcentral.cl/resumen-ipom/-/detalle/resumen-ipom-diciembre-2026)) | Total and core at 12 months and 3 months annualized; the house underlying gauge |
| How deep is the labor slump? | Unemployment 10% in the quarter to October; formal salaried workers down 4.5% y/y in July–September ([INE](https://www.ine.gob.cl/sala-de-prensa/prensa/general/noticia/2026/10/29/la-tasa-de-desocupaci%C3%B3n-nacional-fue-9-8-en-el-trimestre-julio-septiembre-de-2026)) | Seasonally adjusted ENE rate, formal jobs from administrative records, job ads |
| Is activity bottoming? | IMACEC −1.7% y/y in October, non-mining −1.0% ([BCCh](https://www.bcentral.cl/contenido/-/detalle/prensa/nota-de-prensa/imacec-octubre-2026)); 2026 GDP projected at −0.5% | Non-mining IMACEC s.a., 3-month annualized; the house tracker |
| How far will the Banco Central go? | TPM 4.75% after a 25 bp hike on December 15; one board member voted for 50 bp ([statement](https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-diciembre-2026)) | Swap-implied path, EOF median path, board-communication score |

**Composite activity and inflation indicators.** Reuse Furman’s recipe: a robust z-score per indicator against its own history, capped at 4, averaged with equal weight by theme, fading with a half-life of about a month ([composite README](https://github.com/econvitals/replication/tree/main/measures/composite-indicators)). A Chilean list of 14:

- Activity (8): non-mining IMACEC, unemployment rate (inverted, s.a.), formal salaried jobs, internet job ads, e-receipt retail sales, capital-goods imports, IMCE, IPEC.
- Inflation (6): core CPI sin volátiles, CPI excluding food and energy, producer prices, nominal wages (IR), EEE inflation expectation 11 months ahead, 2-year inflation compensation.

Newer experimental series start later, so phase each one in from its first full year.

**Surprise reading.** Chile publishes its consensus, which Furman has to scrape. Score each first print against the last survey taken before it: the EOF for monthly CPI, the EEE for IMACEC. Weight each release by its average release-day move in the 2-year swap rate, as Furman does with the 2-year Treasury.

- November CPI came in at +0.6% m/m against an EOF median of +0.4%, a +0.2 pp surprise ([Emol](https://www.emol.com/noticias/Economia/2026/11/11/1216746/operadores-financieros-banco-central.html)).
- October IMACEC came in at −1.7% y/y against an EEE median of 0.0%, a −1.7 pp surprise ([Emol](https://emol.com/noticias/Economia/2026/11/30/1218618/cuarta-caida-imacec.html)).

**House measures, in build order**

| Measure | What it does | Inputs | Effort |
| --- | --- | --- | --- |
| Underlying inflation gauge | Median of several core measures at 3, 6 and 12 months, each shifted by its long-run gap to headline CPI | BDE core cuts; trimmed mean and weighted median built from INE microdata | Medium |
| Peso attribution | Splits daily CLP moves into global dollar, copper and rate gap, the three drivers the BCCh names for 2026 | BDE FX, copper and swaps; U.S. 2-year yield | Low |
| Long-rate decomposition | 10-year nominal yield = UF yield + inflation compensation; spread to the U.S. 10-year | BDE secondary-market yields | Low |
| Formal-jobs tracker | A monthly payroll proxy, reconciled with ENE | Unemployment-insurance contributors, INE administrative records, ENE monthly subsamples | Medium |
| IMACEC tracker | Bottom-up estimate of the next IMACEC, scored against first prints | INE sectoral indices, weekly trade, e-receipt sales, electricity generation | High |
| Board-communication score | LLM score of statements, minutes, IPoM and speeches, validated against named votes | BCCh documents in Spanish | Medium |

**Conventions.** Use the BCCh’s and INE’s own seasonally adjusted series where they exist (IMACEC, GDP, unemployment). Elsewhere show 12-month changes or run X-13 with Chilean calendar effects: October 2026 had one fewer business day than October 2025. Label UF-indexed yields as real, and date every number with its release vintage.

## Chile-specific pitfalls

Most of the extra work in a Chilean version goes into measurement quirks the U.S. data do not have. Each one below changes how a chart or a composite should be built.

- **Mining noise.** Mining output fell 14.7% y/y in the third quarter of 2026, on weather, maintenance, accidents and lower ore grades ([IPoM summary](https://www.bcentral.cl/resumen-ipom/-/detalle/resumen-ipom-diciembre-2026)). Lead with non-mining measures and chart mining on its own.
- **Rolling-quarter labor data.** ENE rates are three-month averages, so consecutive releases share two-thirds of their sample. Use INE’s seasonally adjusted rate, and build monthly signals from the ENE’s monthly subsamples instead of differencing overlapping quarters.
- **Two CPI histories.** INE’s official variations, used for UF indexation, chain the old baskets; the BCCh’s 2023-basket splice does not match them month by month ([chart note](https://datawrapper.dwcdn.net/Ty8qO/1)). Pick one per chart and say which.
- **Revisions without vintages.** IMACEC is revised as quarterly GDP and the annual accounts arrive ([BCCh blog](https://www.bcentral.cl/w/revisiones-a-las-cifras-de-actividad-economica-pib-e-imacec)). I found no public archive of past vintages like ALFRED, so snapshot every pull from day one and score trackers against first prints.
- **Stale consensus.** The EEE closes the day after the previous CPI release, so its CPI call is about four weeks old when the next one lands ([EEE note](https://www.bcentral.cl/documents/33528/8691614/Gr%C3%A1ficos+%28distribuci%C3%B3n+de+respuestas%29+octubre+2026.pdf/85cb4a95-3c7d-1a37-2177-3c5461a63bfc?t=1791892078622)). Prefer the latest EOF, and record which survey each surprise used.
- **UF indexation.** Long yields, mortgages and many contracts are set in UF, which tracks CPI with a lag. Correct inflation compensation for that lag before reading it as expectations.
- **Experimental statistics.** The BCCh warns that these series may be revised significantly ([BCCh](https://www.bcentral.cl/web/banco-central/areas/estadisticas/estadisticas-experimentales)). Mark them on the page.
- **Market plumbing changed in 2026.** The Bolsa de Santiago moved to a new trading platform on July 20 ([Emol](https://www.emol.com/noticias/Economia/2026/07/30/1207058/cambios-bolsa-de-santiago.html)), and MSCI took over the IPSA on September 1. Check vendor feeds for breaks around both dates.
- **Rate limit and language.** The BDE API allows five distinct series per second, so queue pulls by series. Board documents and press are in Spanish, so test any LLM scoring rubric on Spanish text.

## Build plan

Fork Furman’s architecture instead of designing one. His [replication repository](https://github.com/econvitals/replication) is CC0 and already has the shape you need: shared data readers, one folder per measure with a build script, a tolerance file and a README, and a nightly job that rebuilds each measure and compares it with the live site.

```text
Sources: BCCh BDE API | BCCh web pages | INE files | SP, DIPRES, CMF, Coordinador | market data vendor
    |
    v
Fetch on release days (one calendar) -> Vintage store (every pull kept, dated) -> Measures (one folder each) -> Nightly checks
                                                                                      |                          |
                                                                                      v                          v
                                                     Static site, email briefings, social posts       Public repository (code, nowcast record)
```

The vintage store is the Chile-specific piece: with no public archive of past data vintages, every pull is kept so each tracker can be scored on what was known at the time.

**Stack**

- Python 3.11 or later with pandas, requests and `bcchapi`; Parquet files or DuckDB for the vintage store.
- A scheduler (GitHub Actions cron or a small server) driven by one release calendar scraped from the BCCh calendar and INE’s Agenda Estadística.
- A static site that reads a published data file for each chart. Econvitals keeps the data behind its charts in a public GitHub repository.
- Claude for code, briefings and document scoring, with a second model cross-checking, as Furman does with Codex ([Axios](https://axios.com/2026/10/23/ai-economic-research-analysis)).

**Roadmap, part-time**

1. Weeks 1–2, data: BDE catalog and series registry, about 60 core series, INE and BCCh scrapers, the vintage store and the release calendar.
2. Weeks 3–4, front page: twelve tiles (GDP, non-mining IMACEC, unemployment, CPI, core CPI, TPM, 10-year yield, 10-year minus 2-year, IPSA, copper, CLP/USD, two-year inflation expectations), the four questions and compact tables.
3. Weeks 5–8, composites and checks: the absolute and surprise indices, nightly replication checks, a private beta for a few readers.
4. Months 3–6, house measures: underlying inflation, peso attribution, long-rate decomposition, formal jobs, the IMACEC tracker and the board-communication score; then email briefings and an automated X account.

Launch publicly once the nightly checks have passed for two straight weeks.

## Going further

The strongest Chilean version uses data the U.S. lacks: tax records, published survey consensus and named votes. Five additions would make it more than a translation.

- **Tax-record activity.** The BCCh already publishes sales built from e-invoices and e-receipts, including [daily retail sales](https://www.bcentral.cl/en/areas/estadisticas/estadisticas-experimentales/ivdcm), [regional purchase flows](https://www.bcentral.cl/documents/d/banco-central/nota-tecnica-icvr) and [inter-firm trade credit](https://www.bcentral.cl/areas/estadisticas/estadisticas-experimentales/icce). A weekly activity index built on them has no Econvitals equivalent.
- **An LLM news-risk index.** Clapes UC counts press articles and the BCCh counts posts on X. Scoring each story’s severity with an LLM, separately for economic and political risk, as [Qhawarina](https://x.com/qhawarinape/status/2135376917335265394) now does for Peru, would be new for Chile.
- **Price-setting measures.** INE’s outlet-level price file supports series no agency publishes: the share of prices changing each month, the size of changes and dispersion across products. Rent, utilities, education, telecom and insurance are withheld from the file, so these measures cover goods and part of services.
- **A regional page.** Quarterly regional GDP plus invoice-based regional sales would support regional readings, which Econvitals does not attempt.
- **A copper-and-budget explorer.** A small tool that maps copper prices and activity into central-government revenue would play the role of Furman’s U.S. Fiscal Explorer.

The surprise series and board-communication scores are also research datasets in their own right, on expectations and monetary transmission in a small open economy.

Two conversations would save weeks. Furman is a professor jointly at the Kennedy School and Harvard’s Department of Economics ([ESG profile](https://www.economicstrategygroup.org/members/jason-furman/)), and the site asks for comments at feedback@econvitals.org; his agent setup and nightly checks are the parts most worth asking about. API questions go through the BDE’s [help and support page](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/ayuda_soporte.html).

## Sources

Econvitals

- [Econvitals home page](https://econvitals.org/), [About](https://econvitals.org/about/) and [Methods](https://econvitals.org/methods/)
- [Econvitals replication repository](https://github.com/econvitals/replication) and its [composite indicators README](https://github.com/econvitals/replication/tree/main/measures/composite-indicators)
- Axios, [How AI is transforming economic research and analysis](https://axios.com/2026/10/23/ai-economic-research-analysis), October 23, 2026

Banco Central de Chile

- [BDE API help and terms](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/ayuda_soporte.html) and [API documentation](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/documentacion.html)
- [Statistical release calendar](https://www.bcentral.cl/web/banco-central/calendario-estadistico) and [weekly indicators (ICS)](https://si3.bcentral.cl/webcoyunturasemanal/secure/main.aspx)
- Experimental statistics: [IVDCM](https://www.bcentral.cl/en/areas/estadisticas/estadisticas-experimentales/ivdcm), [IVE](https://www.bcentral.cl/en/areas/estadisticas/estadisticas-experimentales/ive), [IDE](https://www.bcentral.cl/en/web/banco-central/areas/estadisticas/estadisticas-experimentales/ide), [ICCE](https://www.bcentral.cl/areas/estadisticas/estadisticas-experimentales/icce)
- [EEE results, November 2026](<https://www.bcentral.cl/documents/33528/8767472/Gr%C3%A1ficos%2B(distribuci%C3%B3n%2Bde%2Brespuestas)%2Bnoviembre%2B2026.pdf/dd9ed8c5-fb47-3232-2825-6da6fc24b43a?t=1794260760729>); [EOF](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EXP_ECO/MN_EXP_EC11/EXE_EOF_1/637680847754215978) and [IPEC](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EXP_ECO/MN_EXP_EC11/EXE_IPEC_01_M2/637846595284693774) tables in the BDE
- [RPM page](https://www.bcentral.cl/web/banco-central/areas/monetary-politics/monetary-policy-meeting-rpm), [RPM statement, December 2026](https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-diciembre-2026), [IPoM summary, December 2026](https://www.bcentral.cl/resumen-ipom/-/detalle/resumen-ipom-diciembre-2026), [IMACEC, October 2026](https://www.bcentral.cl/contenido/-/detalle/prensa/nota-de-prensa/imacec-octubre-2026)
- [Working Paper 883 on the X-based uncertainty index](https://www.bcentral.cl/contenido/-/detalle/documento-de-trabajo-n-883), [blog on GDP and IMACEC revisions](https://www.bcentral.cl/w/revisiones-a-las-cifras-de-actividad-economica-pib-e-imacec), [SDDS Plus page](https://si3.bcentral.cl/estadisticas/diario1/aplicaciones/NSDP/nsdp.html)
- BDE tables: [core CPI cuts](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_PRECIOS/MN_CAP_PRECIOS/IPC_BS_23_VAR_M/638415283647330892), [SPC swaps](https://si3.bcentral.cl/siete/ES/Siete/Canasta?idCanasta=7V1UL2859), [copper](https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_EI/MN_EI11/EI_PROD_BAS_DIARIO/638358101053598187), [electricity generation](https://si3.bcentral.cl/Bdemovil/BDE/Series/MOV_BD_IS3)

Other public sources

- INE: [CPI page and microdata](https://www.ine.gob.cl/estadisticas-por-tema/precios-e-inflacion/indice-de-precios-al-consumidor), [ENE July–September 2026](https://www.ine.gob.cl/sala-de-prensa/prensa/general/noticia/2026/10/29/la-tasa-de-desocupaci%C3%B3n-nacional-fue-9-8-en-el-trimestre-julio-septiembre-de-2026), [Agenda Estadística 2026](https://www.ine.gob.cl/sala-de-prensa/prensa/general/noticia/2025/12/30/instituto-nacional-de-estad%C3%ADsticas-publica-agenda-estad%C3%ADstica-2026), [formal employment monitor](https://www.ine.gob.cl/estadisticas-experimentales/monitor-de-empleo-formal-rraa), [INE.Stat](https://stat.ine.cl/)
- [Superintendencia de Pensiones contributors report](https://www.spensiones.cl/portal/institucional/594/w3-article-17029.html), [DIPRES execution report, October 2026](https://www.dipres.gob.cl/597/articles-437470_doc_pdf_reporte.pdf), [CMF bank performance, September 2026](https://www.cmfchile.cl/portal/prensa/625/w4-article-114516.html)
- Press: Emol on [November CPI](https://www.emol.com/noticias/Economia/2026/12/07/1219261/ipc-noviembre-2026.html), [the November EOF](https://www.emol.com/noticias/Economia/2026/11/11/1216746/operadores-financieros-banco-central.html), [October IMACEC expectations](https://emol.com/noticias/Economia/2026/11/30/1218618/cuarta-caida-imacec.html) and [the new trading platform](https://www.emol.com/noticias/Economia/2026/07/30/1207058/cambios-bolsa-de-santiago.html); Valora Analitik on [MSCI and the IPSA](https://www.valoraanalitik.com/msci-comenzara-a-administrar-los-indices-bursatiles-de-la-bolsa-de-santiago-como-parte-de-la-integracion-regional/); Portal Innova on [the November IMCE](https://portalinnova.cl/confianza-empresarial-se-situo-en-terreno-pesimista-en-noviembre-pese-a-mejores-perspectivas-para-la-economia/); Chócale on [Clapes UC’s uncertainty index](https://chocale.cl/2026/12/incertidumbre-economica-noviembre/); El País [CPI chart note](https://datawrapper.dwcdn.net/Ty8qO/1)
