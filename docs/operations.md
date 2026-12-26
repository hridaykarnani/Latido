# Operations

How Latido runs and how to maintain it. The plan is in `docs/plan.md`; instructions for Claude Code are in `CLAUDE.md`.

## How it runs

1. **Pull.** The `bde` GitHub workflow pulls every series in `registry/core_series.csv` from the Banco Central's BDE three times a day (scheduled for 09:17, 11:47 and 21:17 in Santiago in summer; the 11:47 run is a backup, because GitHub delays or drops some scheduled runs: on December 23, 2026 they came 4 to 7 hours late), with a full refresh on Sundays. Since December 24, 2026 a Claude scheduled task on Hriday's account ("Latido data pull") also starts the pull at 05:45 and 19:45 Santiago time through the workflow's dispatch API, so GitHub's own schedule is now a backup. A second task, "Latido release-day pull" (created December 24 with Hriday's approval), starts task `release` at 9:15 and 11:15 on weekdays; task `release` pulls only when the calendar lists a release out by then that updates the site. Each pull's job summary shows how long recent releases took to reach the BDE (`scripts/release_lags.py`, from `data/series/_arrivals.csv`). Each raw response is archived before it is transformed; tidy files land in `data/series/` and are committed.
2. **Archive.** New raw responses are pushed to a private repository (`latido-vintages` by default) and also kept as a 90-day run artifact.
3. **Pages.** Inicio, Actividad, Empleo, Inflación, Mercados, Comercio, Fiscal, Internacional, Calendario, Métodos and Acerca de, in Spanish by default with an English button.
4. **Watch for stale series.** After each pull, `scripts/check_staleness.py` warns (an annotation on the run) about any series whose latest observation is older than its usual lag: the sign that a source discontinued a series or changed its code. Fix it by finding the new code in the catalog (`scripts/find_series.py`), never by guessing.
5. **Check and publish.** When data change, the `site` workflow first rebuilds each house measure on its own (`measures/`, `scripts/check_measures.py`) and compares it with what the site computes; mismatches become warnings in the run and show on the Métodos page. Then it builds the site (`scripts/build_site.py`) and publishes it with GitHub Pages: the home page and ten more pages, each in Spanish by default with a button for English (`?lang=en` links straight to it).
6. **Calendar and INE.** The morning pull also refreshes the release calendar (`registry/calendar.csv`) from the Banco Central's statistical calendar, INE's yearly calendar (a PDF) and INE's agenda page. INE publishes next year's calendar at the end of December (the 2026 one on December 30, 2025); until then the calendar page says INE's dates for that year are missing, and from December 31 the run warns if they still are. The Banco Central's calendar has no times, but its weekly agenda puts its statistics at 8:30, so its rows get that time. Its policy meetings and reports (RPM, IPoM, RPF, IEF) are not in that calendar: they come from `registry/policy_calendar.csv`, kept by hand from the Banco Central's policy calendar, which it publishes a year ahead (2027 entered December 25, 2026). Add the next year's rows when it does. It also checks INE's CPI table by product, the ENE tables on underutilization (SU1 to SU4) and informality, and the pension regulator's files (formal jobs, their taxable pay, accepted unemployment-insurance claims and the trigger for the extra payments of the Fondo de Cesantía Solidario), and rewrites their outputs in `data/ine/` and `data/sp/` only when a file changed. A layout change in the claims, trigger or pay files is reported in the run's annotations and leaves the other outputs alone. The morning pull also checks the list of ENE databases and, when INE has published a new one, recomputes the labor market flows (`data/ine/ene_flows.csv`; task `flows` does only that). Pairs whose files have not changed are kept, so a new month downloads two databases of about 38 MB; nothing is archived but each file's SHA-256. Bumping `FORMAT` in `scripts/pull_ine_ene_flows.py` recomputes every pair (about 30 files, half an hour). On Sundays the workflow checks INE's CPI price microdata and, when INE has published a new file, updates `data/ine/cpi_price_changes.csv`. The morning pull also reads the public-domain Federal Reserve series from FRED, the 10-, 5- and 2-year Treasury yields, the 10-year TIPS yield and the broad dollar index (`data/fred/`; task `global` does only that). It also reads the Dirección del Trabajo's newest monthly report on termination notices (`data/dt/dismissals.csv`; task `dt` does only that) and the Comisión Nacional de Energía's workbook of fuel prices by region, when its name changes (`data/cne/fuel_prices.csv`; task `cne` does only that). It also reads the IMF's World Economic Outlook through the DataMapper API (`data/imf/<indicator>.csv`, one column per economy, and `data/imf/source.json` with the edition and the first projection year; task `imf` does only that). The IMF publishes the WEO in April and October: the file changes then, and the reading on Internacional names the edition. The same script reads, once, the IMF's financial conditions index for Chile from the April 2017 GFSR's figure data (`data/imf/fci_chile.csv` and `fci_source.json`), the second view of the index on Mercados. To read it again, delete the two files and run task `imf`. It also reads the Banco Central's monetary policy statements and minutes (`data/bcch/rpm.csv`, with each meeting's tones and the options its minutes weighed, `rpm_terms.csv`, `rpm_phrases.csv` and `rpm_source.json`). The tone is off the site since December 25, 2026 (parked, `research/rpm_tone`), but the reader keeps the record current: the documentation page's lists for this year and last, then any statement or minutes not read yet, newest first. A new meeting's statement appears with the first pull after it is published (it comes out at 18:00 Santiago time, before the 19:45 run), and its minutes with the first pull after they are, one or two weeks later. Task `rpm` does only that and reads every year's list since 2015 (`--docs --seconds 1500`). The Banco Central's site is behind a bot check (Incapsula): the reader waits five seconds between requests and, when the check answers, stops for the run and leaves the rest to the next one. It never tries to get past the check. Bumping `FORMAT` in `scripts/pull_rpm.py` reads every document again (about 200 files at five seconds each, some 20 minutes, within the job's 45-minute limit), and a statement the reader failed on is tried again when `READER` changes. After a change to the dictionary alone, bump `FORMAT` and score the archived documents instead, with no request to the Banco Central: `python scripts/pull_rpm.py --rescore <archive>` on a clone of the private archive (or `data/vintages`), with the `pypdf` version the workflow installs (pinned in `pyproject.toml`: older versions split words in the PDFs), then commit the four files in `data/bcch/`. The pulls see the new format in `rpm_source.json` and keep what it wrote.
7. **Licensed market data.** Before each build, the `site` workflow reads the IPSA's official closes from the Santiago exchange's bulletins and the world markets whose owners license their data, the VIX (Cboe), the S&P 500 (FRED) and bitcoin (Coinbase), with `scripts/pull_ipsa.py` and `scripts/pull_global.py --licensed`. They go to `data/licensed/`, kept between runs in the workflow cache and never committed: the site shows them but offers no download.
8. **The weekly email.** The `mail` workflow (Actions > mail > Run workflow, by hand for now) builds "Datos de la semana" for a Saturday (`scripts/build_email.py`, `chilelatido/mail/`): the week's releases with the figure before and the survey, up to two of the site's charts drawn as PNG by the site's own export in headless Chrome, the week in markets and next week's releases, in Spanish and English. Every email is checked before it is written (no semicolons, no forecast of a policy decision, no number missing from the week's figures). With "keep" ticked, the issue is committed to `emails/semana/<date>/` and the site publishes its web copy at `correo/semana/<date>/`. With "send", the kept issue then goes out through Amazon SES (step 9): `test` to the readers marked as testers, `all` to every confirmed reader once `registry/mail.json` says `sending: true`.
9. **Sending and the reader list.** Readers sign up on `correo/` (`chilelatido/site/mailpages.py`). The form posts to the reader API, a Lambda function in Hriday's AWS account (`chilelatido/mail/readers.py`, made by `aws/latido-mail.yaml`), which keeps readers in DynamoDB and sends one confirmation email (double opt-in: nothing else goes to an address until its owner opens the link). The emails' links lead to `correo/confirmar/`, `correo/preferencias/` and `correo/baja/`, which read the reader's token after the # and call the API, and every email carries the one-click List-Unsubscribe header (RFC 8058). SES publishes bounces and complaints to SNS, and the API takes those addresses off every list. The `mail` workflow's send job (`scripts/send_email.py`, `chilelatido/mail/send.py`) and the `mail-api` workflow, which deploys the API's code when it changes, assume the role `latido-github` with GitHub's OIDC token: there are no AWS keys anywhere. The public logs show counts, never addresses. Two switches in `registry/mail.json`, set only with Hriday's go-ahead: `signup` opens the form to everyone (until then it is reachable with `?prueba=1`) and `sending` allows `send: all`. Setup and costs: `aws/README.md`.

The site shows a curated set: fifteen headline figures, the four questions, section pages and short tables. The registry is what gets pulled and archived; the 25,875-series catalog is only a lookup table for codes.

## One-time setup on GitHub

1. **Token.** Settings > Secrets and variables > Actions > New repository secret, named `BCCHAPI_TOKEN`.
2. **Private archive.**
   - Create a private repository named `latido-vintages`, with a README so it is not empty.
   - Create a fine-grained personal access token (Settings > Developer settings > Personal access tokens > Fine-grained tokens) with access to that repository only and Contents set to Read and write.
   - Save it in this repository as the secret `VINTAGES_TOKEN`. To use another name for the archive, set the repository variable `VINTAGES_REPO` to `owner/name`.
3. **Pages.** Settings > Pages > Build and deployment > Source: GitHub Actions. The site appears at `https://<owner>.github.io/Latido/`.

## Running things by hand

- Actions > bde > Run workflow: task `pull` (update the data; tick "full" to re-pull daily series in full), `smoke` (check the token), `catalog` (rebuild `registry/bde_catalog.csv`), `ine` (INE's CPI microdata), `cpi` (INE's CPI by product), `ene` (INE's ENE tables), `sp` (formal jobs), `cmf` (the IPSA index fund's daily value and bank delinquency), `global` (the FRED series), `imf` (the IMF's World Economic Outlook), `dt` (the Dirección del Trabajo's termination notices), `cne` (the CNE's fuel prices), `rpm` (the Banco Central's statements and minutes, every year since 2015) or `inspect` (fetch official pages or files and summarize them on the `inspect-output` branch).
- Actions > site > Run workflow: rebuild and publish the site.
- Actions > mail > Run workflow: build the weekly email for a Saturday (empty: the latest), keep it and publish its web copy, and send it (`send`: none, test or all).
- Actions > mail-api > Run workflow: deploy the reader API's code again and check that it answers.
- Runs share one concurrency group, so they never overlap. GitHub keeps only one waiting run: starting a third run while one runs and one waits cancels the waiting one. Start them one at a time.
- Results appear as annotations and in the job summary. Runs stop before uploading or committing anything if the token appears in an output. The repository is public, so its run logs are too; GitHub hides the secret's value in them.

## On your computer

1. Install (Python 3.11 or later):

   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -e ".[dev]"
   ```

2. Put your BDE API Key Token in the environment, never in code or chat:

   ```bash
   export BCCHAPI_TOKEN="paste-token-here"   # add this line to ~/.zshrc to keep it
   ```

   Or copy `.env.example` to `.env` (git ignores it), paste the token there, and run `set -a; source .env; set +a`.

3. Useful commands:

   ```bash
   python scripts/smoke_test.py                       # check the token
   python scripts/pull_registry.py                    # update data/series and the local archive
   python scripts/build_site.py --out _site           # build the site into _site/
   python scripts/build_email.py --site _site         # build the latest Saturday's weekly email into emails/
   python scripts/send_email.py --mode dry            # count who would get the newest issue (needs AWS credentials)
   python scripts/package_mail_api.py --out readers.zip   # the reader API's deploy package
   python scripts/find_series.py imacec "no minero"   # search the catalog
   python scripts/add_series.py KEY CODE --indicator "Name" --block activity   # add a registry row
   pytest -q                                          # offline tests
   ```

   To change the code of a key already in `registry/core_series.csv`, edit its `bde_code` (and the catalog's title in `notes`): the next pull sees that `_meta.csv` holds another code and pulls the new series in full, replacing the old file instead of merging into it.

## Token facts

- Free. Enable the API once in the BDE, then copy the token from Mi Cuenta > Apikey Token.
- Valid one year from when you enabled the API. "Renovar Token" renews it; "Extender fecha expiración" extends it. When it expires, update the `BCCHAPI_TOKEN` secret.
- Limit: 5 distinct series per second per account, no daily cap.
- Reuse of the data is allowed with credit to the Banco Central de Chile, stating that transformations are yours.

## Layout

```text
chilelatido/        bde.py (BDE API client), vintage.py (raw archive), pull.py (registry pull), tidy.py (data/series
                    files), metrics.py (growth rates, labels), seasonal.py (the CPI's seasonal adjustment),
                    calendar.py (release calendars), releases.py (release dates), surprises.py (forecast surprises),
                    web.py (official pages and files), ine.py (INE listings, CPI tables and microdata, ENE tables),
                    ene_flows.py (labor flows from ENE microdata), sp.py (pension regulator's files), cmf.py (IPSA
                    index fund), bolsa.py and markets.py (the IPSA's official closes), bcrp.py (EMBIG spreads), banks.py (bank delinquency, CMF),
                    dipres.py (structural balance, public finance reports), dt.py (termination notices), cne.py (fuel prices),
                    globalmarkets.py (VIX, S&P 500, bitcoin, FRED), imf.py (World Economic Outlook), cen.py (the CEN's API, on hold)
chilelatido/site/   fmt.py (languages and formats), data.py (reads the data), charts.py (chart specs), home.py and
                    front.py (front page), sections.py (section pages), pages.py (menu, calendar, methods, about,
                    rendering), search.py, ics.py, measures.py (house measures as the site computes them), and one
                    module per topic: trackers.py, tracker_panels.py, demand.py,
                    households.py, productivity.py, composite.py, sentiment.py, labor_panels.py, labor_costs.py,
                    cpi_parts.py, momentum.py, underlying.py, sticky.py, surveys.py, long_rates.py, fiscal.py,
                    fiscal_parts.py, trade.py, capital.py, trade_credit.py, world.py, weo.py, currencies.py,
                    peso_drivers.py, dismissals.py, consumption.py (supermarkets, tourism), fuel.py, taxable_pay.py,
                    fci.py (the financial conditions index), policy_rules.py (the TPM against Taylor rules),
                    surprise_index.py (surprise indices and policy surprises), tools.py (the calculators:
                    forms whose arithmetic runs in the browser, in site/static/tools.js), debt_simulator.py (the
                    debt simulator, a tool of the same kind), regions.py (the region picker of the regional
                    charts on Actividad and Empleo), sector_spread.py (the breadth and dispersion of employment
                    across sectors)
chilelatido/mail/   weekly.py (the weekly email's figures), render.py (HTML and text), images.py (charts as PNG),
                    guard.py (checks before sending), archive.py (issues in emails/, web copies in correo/),
                    readers.py (the reader API: sign-up, confirmation, preferences, unsubscribing, bounces),
                    send.py (sending an issue through SES)
aws/                latido-mail.yaml (the AWS side of the emails, deployed once from CloudShell) and its README
scripts/            command-line entry points, listed in scripts/README.md
measures/           one folder per house measure: build.py (independent rebuild), check.json, README.md; the index
                    is measures/README.md
research/           work that is not on the site yet (the next-IMACEC estimate, the Consejo's tone) and the research
                    behind the financial conditions index, each with its own README
emails/             issued emails, one folder per issue: web copies, the emails with readers' links as placeholders,
                    charts, meta.json
site/               templates (base, macros, index, section, calendar, methods, correo, mail/), static/style.css, static/charts.js,
                    static/search.js, static/tools.js (the calculators), static/correo.js (the email pages), static/fonts (Archivo, SIL OFL)
registry/           core_series.csv (what we track), bde_catalog.csv (generated lookup table), calendar.csv,
                    fiscal_targets.csv (the fiscal decrees' targets), neutral_rate.csv (the Banco Central's neutral
                    TPM by IPoM revision, for the policy rules), mail.json (where the AWS side of the emails is,
                    and the signup and sending switches), mail_lists.csv (the emails readers can choose)
data/series/        tidy CSV per registry key plus _meta.csv (committed by the bde workflow)
data/ine/           CPI by product and its trend measures, the microdata price changes, the ENE tables and labor
                    flows, and the source records
data/sp/            formal jobs, their taxable pay, unemployment-insurance claims and the extra-payments trigger
                    (pension regulator)
data/cmf/           the IPSA index fund's daily value (CMF), for the daily IPSA estimate, and bank delinquency by
                    portfolio from the CMF's monthly workbooks
data/bcrp/          EMBIG sovereign spreads (Peru's central bank)
data/dipres/        the structural balance by year and the public finance reports' projections (Dipres)
data/fred/          the 10-year and 2-year Treasury yields, the 10-year TIPS yield and the broad dollar indexes
                    (DTWEXBGS, and DTWEXB before 2006; public domain, FRED)
data/global/        the Federal Reserve Board's excess bond premium and the OFR's financial stress index (public)
data/imf/           the IMF's World Economic Outlook, one file per indicator, and source.json (edition); fci_chile.csv,
                    the IMF's financial conditions index for Chile (GFSR April 2017), and fci_source.json
data/dt/            termination notices from the Dirección del Trabajo's monthly reports, and source.json
data/bcch/          the Banco Central's monetary policy statements and minutes: decisions, votes, tone, scored words and phrases
data/cne/           fuel prices at the pump by region (Comisión Nacional de Energía), and source.json
data/licensed/      the IPSA's official daily closes, the VIX, the S&P 500 and bitcoin (gitignored; site workflow cache)
data/vintages/      raw responses and run logs (gitignored; archived in the private repository)
.github/workflows/  tests.yml (offline tests), bde.yml (data pulls), site.yml (checks, build and publish)
tests/              offline tests and synthetic fixtures
docs/plan.md        the plan
```
