"""Update data/dipres/structural.csv, Chile's structural and actual balances by year since 2001, from Dipres.

Usage:  python scripts/pull_dipres.py [--url URL]
Runs with the morning pull and task dipres. Reads Dipres's page on the cyclically adjusted balance, takes the newest
"Gráficos Indicador BCA <year>" workbook it links (then the last one known, chilelatido.dipres.FALLBACK), archives the
page and the workbook under data/vintages/web/ before reading them, checks sheet BE (chilelatido/dipres.py) and
writes the file only when it changes. It never replaces the file with one that ends in an earlier year.
data/dipres/source.json records the workbook's address and digest, and when its latest year first appeared.
Exit codes: 0 updated or unchanged, 1 no usable workbook (the file is left as it was).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.dipres import COLUMNS, FALLBACK, PAGE, read_workbook, workbook_links  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import _decode, fetch  # noqa: E402

OUT = ROOT / "data" / "dipres" / "structural.csv"
STATE = ROOT / "data" / "dipres" / "source.json"


def candidates(store: VintageStore, session: requests.Session) -> list[tuple[int | None, str]]:
    """Workbooks to try, newest first: those the page links, then the fallback."""
    out: list[tuple[int | None, str]] = []
    try:
        page = fetch(PAGE, store, session)
    except requests.RequestException as exc:
        print(f"The BCA page could not be read ({type(exc).__name__}).")
        page = None
    if page is not None and page.status == 200:
        out = list(workbook_links(_decode(page.content)))
        listed = ", ".join(f"{year} ({url.rsplit('/', 1)[-1]})" for year, url in out) or "none"
        print(f"The BCA page links these chart workbooks: {listed}.")
    elif page is not None:
        print(f"The BCA page answered HTTP {page.status}.")
    for year, url in sorted(FALLBACK.items(), reverse=True):
        if url not in {u for _, u in out}:
            out.append((year, url))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="read this workbook instead of looking for the newest")
    args = parser.parse_args(argv)
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    tries = [(None, args.url)] if args.url else candidates(store, session)
    before = pd.read_csv(OUT).set_index("year") if OUT.exists() else None
    for title_year, url in tries:
        try:
            got = fetch(url, store, session, timeout=120)
        except requests.RequestException as exc:
            print(f"{url}: {type(exc).__name__}")
            continue
        if got.status != 200:
            print(f"{url}: HTTP {got.status}")
            continue
        try:
            frame = read_workbook(got.content)
        except ValueError as exc:
            print(f"{url}: {exc}")
            continue
        last = int(frame.index[-1])
        if before is not None and len(before) and last < int(before.index[-1]):
            print(f"{url} ends in {last}, before the saved file ({int(before.index[-1])}); trying the next one.")
            continue
        return write(frame, url, got.content, title_year)
    print("No usable workbook; data/dipres/structural.csv was left as it was.")
    return 1


def write(frame: pd.DataFrame, url: str, content: bytes, title_year: int | None) -> int:
    text = frame[COLUMNS].round(6).to_csv(lineterminator="\n")
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    last = int(frame.index[-1])
    changed = not OUT.exists() or OUT.read_text() != text
    if changed:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        # When the latest year first appeared; unknown on the first run, since the file was published before it.
        seen = state.get("last_year_seen_at", "") if state.get("last_year") == last else (now if state else "")
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text)
        STATE.write_text(json.dumps({"url": url, "title_year": title_year, "sha256": hashlib.sha256(content).hexdigest(),
                                     "retrieved_at": now, "first_year": int(frame.index[0]), "last_year": last,
                                     "last_year_seen_at": seen}, indent=1) + "\n")
    latest = frame.loc[last]
    print(f"{'Updated' if changed else 'Unchanged'}: {len(frame)} years, {frame.index[0]} to {last}, from {url}.")
    print(f"{last}: structural balance {latest['structural']:+.2f}% of GDP, actual {latest['actual']:+.2f}%, "
          f"structural revenue {latest['structural_revenue']:.2f}%, spending {latest['spending']:.2f}%.")
    for year in frame.index[-4:-1]:
        print(f"{year}: structural {frame.loc[year, 'structural']:+.2f}%, actual {frame.loc[year, 'actual']:+.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
