# ChileLatido

A running read on the Chilean economy, modeled on Jason Furman's Econvitals. The plan is in `docs/plan.md`; instructions for Claude Code are in `CLAUDE.md`.

## Quick start on your computer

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

3. Check the token: `python scripts/smoke_test.py` prints the last five values of the observed dollar.
4. Download the catalog of every BDE series: `python scripts/build_catalog.py` writes `registry/bde_catalog.csv`.
5. Find codes: `python scripts/find_series.py imacec "no minero"`, then copy them into `registry/core_series.csv`.
6. Run the offline tests: `pytest -q`.

## Pulling from GitHub Actions

Use this when the place you work cannot reach `si3.bcentral.cl`, for example a claude.ai account on an organization plan, where only the admin can allow domains.

1. Add the token as a repository secret: on GitHub, Settings > Secrets and variables > Actions > New repository secret, named `BCCHAPI_TOKEN`.
2. Run the `bde` workflow: Actions > bde > Run workflow, with task `smoke` (check the token) or `catalog` (also rebuild and commit `registry/bde_catalog.csv`).
3. Results appear as annotations and in the job summary. Raw responses are kept as a 90-day artifact. The run stops before uploading or committing anything if the token appears in an output.

The repository is public, so its run logs are too; GitHub hides the secret's value in them.

## Cloud sessions (Claude Code on the web and project threads)

Edit the session's cloud environment at claude.ai/code:

- **Network access:** Limited, keep "Allow package managers" checked, and add the hosts listed in `CLAUDE.md` to Allowed domains.
- **Environment variables:** `BCCHAPI_TOKEN=...`. Anyone who uses the environment can read it; a personal environment is only you.
- **Network secrets** attach keys as request headers, but the BDE expects the token in the URL, so use the variable unless the secret form offers a query-parameter type.

## Token facts

- Free. Enable the API once in the BDE, then copy the token from Mi Cuenta > Apikey Token.
- Valid one year from when you enabled the API. "Renovar Token" renews it; "Extender fecha expiración" extends it.
- Limit: 5 distinct series per second per account, no daily cap.
- Reuse of the data is allowed with credit to the Banco Central de Chile, stating that transformations are yours.

## Layout

```text
chilelatido/      package: bde.py (API client), vintage.py (raw-response archive)
scripts/          smoke_test.py, build_catalog.py, find_series.py, check_no_secrets.py
.github/workflows tests.yml (offline tests), bde.yml (BDE calls from GitHub's machines)
registry/         core_series.csv (what we track), bde_catalog.csv (generated)
tests/            offline tests and synthetic fixtures
docs/plan.md      the plan
data/vintages/    every raw response, dated (gitignored)
```
