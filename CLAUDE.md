# ChileLatido

A running read on the Chilean economy, modeled on Jason Furman's Econvitals (econvitals.org). The full plan, with sources, is in `docs/plan.md`; how it runs and how to maintain it is in `docs/operations.md`. The repository is public: `README.md` is for the public (what the project is, that Claude does most of the work with little supervision, that all data are public), not for setup notes. Follow Econvitals' replication layout (github.com/econvitals/replication, CC0): shared data readers, one folder per house measure, and a nightly check that rebuilds each measure and compares it with what the site shows.

## Layout

- `chilelatido/bde.py`: client for the Banco Central's BDE REST API (token from `BCCHAPI_TOKEN`, rate limit, retries, redaction).
- `chilelatido/vintage.py`: append-only archive of every raw response under `data/vintages/` (gitignored).
- `chilelatido/pull.py`: pulls every BDE row of the registry; archives the raw response first, skips responses identical to the last saved one, merges a window from January 1 of last year for daily series (full history on `--full` runs or when no file exists), logs every run under `data/vintages/_runs/`.
- `chilelatido/tidy.py`: `data/series/<key>.csv` (date, value) and `data/series/_meta.csv`.
- `chilelatido/metrics.py`: growth rates, annualized changes, step changes, period labels, swap-implied forwards.
- `chilelatido/site/`: the site, built from `data/series`, `data/ine`, `data/sp`, `data/cmf` (and `data/licensed` when present) and `registry/calendar.csv`. `fmt.py` (languages and formats, class `F`), `data.py` (series, calendar, release dates), `charts.py` (chart specs and data tables; kinds line, step, bars, dots, segments), `home.py` (tiles, Coming up, the four questions, the latest-readings tables, including a short trade and public-finances table), `sections.py` (Actividad, Empleo, Inflación, Mercados, Internacional), `trade.py` (Comercio: exports by sector, imports by type, balance with FOB imports, weekly periods ending on the 7th, 15th, 23rd and month end, Cochilco copper, current account), `fiscal.py` (Fiscal: central government balance as % of GDP, real revenue and spending, taxes, Codelco, gross debt; and the bank-credit section of Mercados), `trackers.py` and `tracker_panels.py` (GDP tracker from the SA IMACEC, IMACEC contributions by sector, job ads per unemployed, unemployment by region, house prices over wages), `measures.py` (the house measures' latest values, for the checks), `pages.py` (menu, calendar and methods pages, rendering). Every page has both languages from the same numbers; Spanish is the default and the button, `?lang=en` (or the older `#en`) or the reader's last choice picks the version. English links carry `?lang=en`. In-page ids are plain in Spanish and start with `en-` in English. Templates (`base`, `macros`, `index`, `section`, `calendar`, `methods`) and assets in `site/`.
- `chilelatido/calendar.py`: release calendar. BCCh: the statistical calendar's JSON (POST `{"anio", "tipoEventoId": 0}` to the page's Liferay resource URL; categories from the page's tabs), falling back to the page's HTML for the year it shows. INE: the yearly calendar PDF (monthly products with their reference periods; rows that are not one day per month are skipped), then the agenda page (rest of the current month, with times), which replaces only the days it still shows.
- `chilelatido/releases.py`: when each latest figure was released (the "Publicado" column): the calendars, matched by release name and reference period, else the first pull that saw the observation (`last_seen` in `_meta.csv`, set by `pull.py`). Market series are "a diario".
- `chilelatido/surprises.py`: CPI against the last EOF of the same month; IMACEC against the EEE median (the survey of month m is about m-1).
- `chilelatido/ine.py`: INE download listings (POST `<page>/hijosCarpeta/` and `<page>/getArchivos/` with `idFolder`); the CPI table by product ("IPC CSV" in CUADROS ESTADÍSTICOS > Base anual 2023=100, semicolons and decimal commas; `read_cpi_table`, `cpi_products`, `underlying`); and the CPI price microdata: one row per outlet, variety and month (price, non-comparable replacement price, replacement accepted, collected, quantity, unit); `price_changes()` gives the monthly share of comparable quotes that changed, rose or fell, and the median change. Output in `data/ine/cpi_price_changes.csv`; `data/ine/cpi_microdata_source.json` records which file it came from.
- ENE tables (in `chilelatido/ine.py`): the workbooks "Indicadores complementarios a la tasa de desocupación" (`complementarios.xlsx`, series vigentes) and "Informalidad laboral y tasa de ocupación informal" (`informalidad_tasas.xlsx`), found through the getArchivos listings of the employment and informality pages; sheet `AS` is national, both sexes. Each header spans a "nota" column and the value to its right; "Año" is the year of the quarter's middle month (Nov - Ene 2010 ends in January 2011); quarters are dated by their last month, as in the BDE. `scripts/pull_ine_ene.py` (task `ene` and the morning pull) writes `data/ine/ene_underutilization.csv` (levels in thousands, unemployment rate, SU1 to SU4) and `data/ine/ene_informality.csv`, and refuses a table whose rates do not match its own levels. `chilelatido/site/labor_panels.py` shows them on Empleo (Subutilización, Informalidad).
- `chilelatido/site/sentiment.py`: the Confianza section of Actividad (IMCE business confidence by sector, IPEC) and firms' expected inflation (IMCE) on Inflación.
- `chilelatido/sp.py`: formal jobs from the Superintendencia de Pensiones: `total_cotizantes_por_mes.xls` and `cotizantes.xls` (by contract type) under `www.spensiones.cl/inf_estadistica/series_sc/`, with layout checks. `scripts/pull_sp.py` writes `data/sp/contributors.csv` and `data/sp/source.json` (when the latest month first appeared). The series lags about seven months.
- `chilelatido/markets.py`: the IPSA's daily closes from Yahoo Finance (`^IPSA`), with the session still open dropped; `scripts/pull_ipsa.py` (site.yml) checks their monthly averages against the BDE's monthly IPSA (a monthly average). Yahoo answers HTTP 429 to plain requests from GitHub's runners; making the request look like a browser to get past that was blocked by a safety check in a Claude session, so do not add it unless the user asks for it explicitly.
- `chilelatido/cmf.py`: the daily IPSA estimate the site uses when Yahoo's closes are missing: the CMF's daily "valor cuota" of the ETF IT NOW MSCI IPSA fund (Itaú, admins 96980650, ffmm 9019; `fm.fm_bpr_dia.php` with `dia2_select, mes2, anno2, dia3_select, mes3, anno3`; numbers in the page's script arrays, Chilean format), trading days only, scaled each month to the BDE's monthly IPSA (last factor carried forward). `scripts/pull_cmf_ipsa.py` writes `data/cmf/ipsa_fund.csv` (bde workflow, every pull; task `cmf`, full history with `full`). `Data.ipsa_daily()` and `ipsa_source()` pick Yahoo, else the estimate, else nothing.
- `chilelatido/web.py`: fetches pages and files from the official hosts only, archives them raw (`VintageStore.save_bytes`), summarizes them (text, selects, file links, where a text sits, regex matches in the raw document, PDF text, Excel sheets).
- `scripts/`: `smoke_test.py`, `build_catalog.py`, `find_series.py`, `add_series.py`, `pull_registry.py`, `build_calendar.py`, `pull_ine_cpi.py`, `pull_ine_cpi_products.py`, `pull_ine_ene.py`, `pull_sp.py`, `pull_ipsa.py`, `pull_cmf_ipsa.py`, `check_measures.py`, `build_site.py`, `inspect_source.py`, `gh_notice.py`, `check_no_secrets.py`.
- `.github/workflows/`: `tests.yml` (offline tests on every push), `bde.yml` (BDE calls; see below) and `site.yml` (build and publish with GitHub Pages).
- `registry/core_series.csv`: the indicators tracked and their source codes. `registry/bde_catalog.csv` is generated by `build_catalog.py` and is only a lookup table.
- `tests/`: offline tests. Run `pytest -q`.
- `measures/<name>/`: one folder per house measure with `build.py` (an independent rebuild from the committed data, plain pandas, shared readers in `measures/_common.py`; some add `benchmarks()` against published figures), `check.json` (values compared and tolerance) and `README.md`. `chilelatido/site/measures.py` lists the same values as the site computes them; `scripts/check_measures.py` compares the two before every site build (site.yml), warns on mismatches and the Métodos page shows the result. A new house measure gets a folder here.

## Rules

1. **Secrets.** Read the BDE token only from the `BCCHAPI_TOKEN` environment variable. Never print, log, commit or write it to a file, and never ask the user to paste it into chat. It travels in the URL query string, so keep error messages redacted with `chilelatido.bde.redact`, never chain exceptions to request errors, and never turn on requests or urllib3 debug logging.
2. **Rate limit.** The BDE allows 5 distinct series per second per account. Always go through `BDEClient` (it spaces calls to 4 per second) and never parallelize BDE calls.
3. **Vintages.** Save every raw response before transforming it; `BDEClient` does this when it is given a `VintageStore`. Never edit or delete anything under `data/vintages/`.
4. **Series codes.** Never guess a BDE code. Find it in `registry/bde_catalog.csv` with `scripts/find_series.py`, then record it in `registry/core_series.csv` with the catalog's Spanish title in `notes`.
5. **Tests stay offline.** Unit tests use fixtures and fakes, never the network. Mark any hand-made fixture as synthetic.
6. **Labels.** Say which CPI history a chart uses: INE's official variations or the BCCh's 2023-basket splice. Show non-mining activity first. Use the BCCh's and INE's own seasonally adjusted series where they exist. Label UF-indexed yields as real.
7. **Blocked hosts.** If a request is blocked in a cloud session, report the host to the user. Do not try other hosts.
8. **Curated front page.** The site shows a chosen set (twelve tiles, the four questions, short tables), never the whole registry or catalog. Add a series to the page only when it answers one of the questions or belongs in a table.
9. **Surveys.** EOF series are dated by survey round: compare with the previous round, and remember that the EOF CPI expectation refers to the survey's own month. Say which survey a number comes from and when it was taken.
10. **Check before showing.** Before a series goes on the page, compare its latest value with the published figure. `labor_cost` (F049.CMH.IND.HIST.Z.M) looks like 12-month changes rather than index levels, so it stays off the page until checked.
11. **Both languages.** Every text on the page goes through `F.t(es, en)` and every number through `F` (Spanish: decimal comma, thousands point, "23 dic 2026", "pb"). Spanish is the default; never ship a string in one language only. Release names from the calendars stay in Spanish.
12. **Release dates.** The "Publicado" column comes from `releases.py` only: a calendar match or the first pull that saw the figure. Never type a release date by hand; show a dash when neither source has it.
13. **Neutral wording.** Readings describe what the numbers did; they do not predict the central bank's next move or take sides. Check the direction of recent moves before writing a question or lede (the TPM rose in December 2026).

## Commands

```bash
pip install -e ".[dev]"
pytest -q
python scripts/smoke_test.py
python scripts/build_catalog.py
python scripts/pull_registry.py [--full] [--keys uf,tpm]
python scripts/check_measures.py --out checks.json
python scripts/build_site.py --out _site --checks checks.json
python scripts/find_series.py imacec "no minero" --freq MONTHLY
python scripts/add_series.py KEY CODE --indicator "Name" --block activity [--after KEY]
```

## BDE API facts

- Endpoint: `https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx`
- `function=GetSeries&timeseries=CODE&firstdate=YYYY-MM-DD&lastdate=YYYY-MM-DD`; observations in `Series.Obs` as `indexDateString` (DD-MM-YYYY), `value` (string, `NaN` when missing) and `statusCode`.
- `function=SearchSeries&frequency=DAILY|MONTHLY|QUARTERLY|ANNUAL`; catalog in `SeriesInfos`.
- Negative `Codigo` means an error: -5 invalid credentials, -50 series not found, -1 invalid date or frequency.
- The token is valid for one year after the API is enabled; the user renews it at the BDE.
- Reuse is allowed with credit to the Banco Central de Chile and a note that transformations are ours.

## Hosts this project reads

`si3.bcentral.cl`, `www.bcentral.cl`, `www.ine.gob.cl`, `stat.ine.cl`, `www.spensiones.cl`, `www.dipres.gob.cl`, `www.cmfchile.cl`, `www.coordinador.cl`. Cloud sessions reach them only if they are in the environment's Allowed domains.

Licensed market data: `query1.finance.yahoo.com` (Yahoo Finance's chart endpoint) for the IPSA's daily closes only, read by `scripts/pull_ipsa.py` in `site.yml` into `data/licensed/` (gitignored, kept in the workflow cache). Like Econvitals with the S&P 500, show it on the site but never commit or publish the file; `chilelatido/markets.py` explains why.

## Where BDE calls run

The claude.ai account behind this project is on an organization plan, where only the admin can allow domains, so cloud sessions cannot reach the BDE. Calls run in GitHub Actions instead: `.github/workflows/bde.yml`, with the token in the repository secret `BCCHAPI_TOKEN`. It pulls the registry twice a day (12:17 and 00:17 UTC) and in full on Sundays, commits `data/series/`, pushes new raw responses to the private archive repository (`VINTAGES_REPO`, default `<owner>/latido-vintages`, when the secret `VINTAGES_TOKEN` exists), then calls `site.yml` to rebuild and publish the page.

- Start a run: `gh api -X POST repos/hridaykarnani/Latido/actions/workflows/bde.yml/dispatches -f ref=main -f "inputs[task]=pull"` (or `smoke`, `catalog`; add `-F "inputs[full]=true"` for a full pull). If the session's GitHub access cannot start workflows, ask the user to click Run workflow in the Actions tab.
- Read results from the run's annotations (`gh api repos/hridaykarnani/Latido/check-runs/<job id>/annotations`) and from files the run commits, such as `registry/bde_catalog.csv` (`git pull`).
- Raw responses are kept as a 90-day run artifact. `scripts/check_no_secrets.py` fails the run before anything is uploaded or committed if the token appears in an output.
- Runs never overlap (concurrency group `bde`), which keeps rule 2.
- The morning pull (and any pull started by hand) also updates `registry/calendar.csv`, `data/sp/` (task `sp` does only that), INE's CPI by product (`data/ine/cpi_products.csv`, `cpi_underlying.csv`; task `cpi` does only that) and INE's ENE tables (`data/ine/ene_*.csv`; task `ene` does only that). Task `ine` (also on Sundays) updates the microdata outputs in `data/ine/` too.
- GitHub keeps one waiting run per concurrency group: a third dispatch cancels the waiting one. Start runs one at a time.
- To write a parser for a page or file this session cannot reach, run the `inspect` task: `-f "inputs[task]=inspect" -f "inputs[urls]=URL1 URL2" -f "inputs[find]=TEXT1|TEXT2###REGEX1||REGEX2"`. The full summary is committed to the `inspect-output` branch (`git fetch origin inspect-output; git show FETCH_HEAD:inspect.txt`); annotations hold only the first 4 KB.

## Current phase: 1, data (weeks 1 and 2)

- [x] Smoke-test the token: run the `bde` workflow with task `smoke` (passed December 22, 2026).
- [x] Build the catalog (`bde` workflow, task `catalog`; 25,875 series) and fill `bde_code` for every BDE row of `registry/core_series.csv`. `tests/test_registry.py` fails if a code is not in the catalog.
- [x] Write `scripts/pull_registry.py`: pull every registry series into the vintage store and write tidy CSVs (first pull December 23, 2026: 47 series).
- [x] Release calendar: the BCCh statistical calendar, INE's yearly calendar (PDF) and INE's agenda page into `registry/calendar.csv`.
- [x] INE readers: the CPI microdata zip (first run December 23, 2026: 5.9 million outlet-variety-months, January 2024 to August 2026). ENE files still to do.

Phase 2, the site: built (`chilelatido/site/`). Home (twelve tiles, Coming up, four questions, latest readings with release dates) and a menu across the top like Econvitals': Actividad, Empleo, Inflación, Mercados, Internacional, Calendario, Métodos, each with sub-sections. House measures on the page: CPI price changes from INE's microdata, CPI and IMACEC surprises, swap-implied TPM path, inflation compensation, real wages, IVDCM 28-day change, Chile against its Pacific Alliance peers. Also: inflation by component (goods and services without volatile items, food, energy) and the 13 divisions' contributions to 12-month inflation (weights times changes; they add up to the headline), microdata price changes by division, and formal jobs from the Superintendencia de Pensiones. Replication checks: `measures/` (fourteen folders; benchmarks against INE's published CPI and unemployment, official GDP, monthly exports and the BDE's monthly IPSA). New pages on December 23: Comercio (trade) and Fiscal, plus credit (Mercados), GDP tracker and sectors (Actividad), regions and job ads per unemployed (Empleo), inflation dispersion, skew and the average of core measures (Inflación). Checked against published figures: exports November 2026 US$10,007 million (+12.4%), copper US$5,377 million, FOB trade surplus US$1,850 million; Dipres's 12-month balance −1.5% of GDP and real revenue +7.2% (October 2026). Daily IPSA: Yahoo Finance's closes when the site build can read them (licensed, not committed; Yahoo refuses GitHub's runners for now), else the CMF index-fund estimate. Inflation trend from INE's CPI by product (`scripts/pull_ine_cpi_products.py`, task `cpi` and the morning pull): weighted median, 10% trimmed mean and share of the basket above 3%, weighting each product by its basket weight times its index a year earlier so the untrimmed mean equals the headline. ENE tables on Empleo: underutilization SU1 to SU4 and informality (Aug–Oct 2026: SU4 23.6%; informality 27.0%, +0.8 pp, women 29.3%, men 25.2%, as in INE's release). Confidence on Actividad: IMCE by sector (November 2026: 47.26, as in ICARE-UAI's report) and IPEC; firms' expected inflation (IMCE, 4.2%) on Inflación. Still to do: ENE microdata (flows).
