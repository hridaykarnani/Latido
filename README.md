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
scripts/          smoke_test.py, build_catalog.py, find_series.py
registry/         core_series.csv (what we track), bde_catalog.csv (generated)
tests/            offline tests and synthetic fixtures
docs/plan.md      the plan
data/vintages/    every raw response, dated (gitignored)
```
