# Scripts

Command-line entry points. Each one's docstring has its usage. The `bde` workflow runs the pulls (see
`docs/operations.md`), the `site` workflow runs the market pulls, the checks and the build. `tests/test_layout.py`
fails if a script is missing here.

## Data from the Banco Central (BDE API, token in `BCCHAPI_TOKEN`)

| Script | What it does |
|---|---|
| `smoke_test.py` | Checks that the token works: the observed dollar for the last 30 days. |
| `build_catalog.py` | Downloads the full BDE catalog into `registry/bde_catalog.csv` (a lookup table only). |
| `find_series.py` | Searches the catalog by keywords, ignoring accents and case. |
| `add_series.py` | Adds a series to `registry/core_series.csv` with the catalog's title. |
| `pull_registry.py` | Pulls every registry series into the raw archive and `data/series/`. |
| `check_staleness.py` | Warns about series older than their usual publication lag. |
| `release_today.py` | Whether the calendar lists a release today that updates the site, for the release-day pull (task `release`). |
| `release_lags.py` | How long each release took to reach the BDE, from the pulls' log of arrivals (`data/series/_arrivals.csv`). |

## Other sources

| Script | What it does |
|---|---|
| `build_calendar.py` | The release calendar (`registry/calendar.csv`) from the Banco Central's and INE's calendars, with the Banco Central's 8:30 times and its policy meetings and reports from `registry/policy_calendar.csv`. |
| `pull_ine_cpi.py` | INE's CPI price microdata: the share of prices that change (`data/ine/cpi_price_changes*.csv`). |
| `pull_ine_cpi_products.py` | INE's CPI table by product and the inflation trend measures. |
| `pull_ine_ene.py` | INE's ENE tables: underutilization, informality, sectors, hours and ages. |
| `pull_ine_ene_flows.py` | Labor market flows from INE's ENE microdata (`data/ine/ene_flows.csv`). |
| `pull_dt.py` | Termination notices (dismissal letters) from the Dirección del Trabajo's monthly reports. |
| `pull_cne.py` | Retail fuel prices by region (gasoline, diesel, kerosene) from the Comisión Nacional de Energía's workbook. |
| `pull_cochilco.py` | Copper's LME cash and three-month prices from Cochilco: the monthly summaries and each day's La Rueda (out about 10:30 Santiago time). |
| `pull_rpm.py` | The Banco Central's monetary policy statements and minutes: each meeting's date, decision, vote, tone score and the options its minutes weighed, and every scored phrase (the tone is off the site since December 25, 2026, see `research/rpm_tone`) (`--docs` lists the documentation page's links, `--rescore ARCHIVE` scores every meeting again from a vintage archive with no request, after a change to the dictionary). |
| `pull_sp.py` | Formal jobs, unemployment-insurance claims, the extra-payments trigger and contributors' taxable pay (Superintendencia de Pensiones). |
| `pull_cmf_ipsa.py` | The IPSA index fund's daily value from the CMF, for the daily IPSA estimate. |
| `pull_cmf_delinquency.py` | Bank loans 90 days or more overdue, by portfolio, from the CMF's monthly workbooks. |
| `pull_ipsa.py` | The IPSA's official daily closes from the Santiago exchange's bulletins (licensed, not committed). |
| `pull_bcrp.py` | EMBIG sovereign spreads from Peru's central bank. |
| `pull_dipres.py` | Dipres's structural balance by year and the quarterly public finance reports' projections. |
| `pull_global.py` | World markets: the VIX, the S&P 500 and bitcoin (licensed), six Federal Reserve series from FRED (public), the US Treasury's daily par yield curve (public, `data/treasury/`, the yields' newest days), and the Fed Board's excess bond premium and the OFR's financial stress index (public, `data/global/`, for the financial conditions index). |
| `pull_imf.py` | The IMF's World Economic Outlook through the DataMapper API, and once the IMF's financial conditions index for Chile (GFSR April 2017, Figure 3.2). |
| `check_cen.py` | Checks the CEN's API key (on hold). |
| `inspect_source.py` | Fetches official pages or files and summarizes them, to write a parser (task `inspect`). |

## Site and checks

| Script | What it does |
|---|---|
| `check_measures.py` | Rebuilds each house measure in `measures/` and compares it with the site and the benchmarks. |
| `build_site.py` | Builds the site into a folder (`_site/` by default), with the web copies of the issued emails. |
| `build_email.py` | Builds the weekly email, "Datos de la semana", into `emails/semana/<date>/` (workflow `mail`). Sends nothing. |
| `send_email.py` | Sends an issue through Amazon SES to the reader list (`--mode dry`, `test` for testers, `all` once `registry/mail.json` allows it), workflow `mail`. Prints counts, never addresses. |
| `package_mail_api.py` | Zips the reader API (`chilelatido/mail/readers.py` and `registry/mail_lists.csv`) for its Lambda function. Workflow `mail-api` uploads it. |
| `check_no_secrets.py` | Fails a run if the BDE token appears in anything about to be published. |
| `gh_notice.py` | Prints a text file as GitHub Actions annotations. |
