"""Labor market flows from INE's ENE microdata: data/ine/ene_flows.csv.

Usage:  python scripts/pull_ine_ene_flows.py [--quarters 28] [--years 8]
Runs in the bde workflow (task flows, and the morning pull). Lists the ENE databases on INE's employment page
(BASES DE DATOS, one folder per year), picks the CSV files three months apart that the flows need (the latest pair and
the pairs ending in March, June, September and December), and writes one row per pair: the weighted rates at which
people moved between employment, unemployment and inactivity, unadjusted and margin-adjusted (``_adj``; see
chilelatido.ene_flows).
The databases are about 38 MB each, too large for the raw archive, so data/ine/ene_flows_source.json records each
file's address, size and SHA-256 instead. Pairs whose two files have the same addresses as last time keep their rows,
so a new month costs two downloads; files without the needed columns are listed as unusable and skipped.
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

from chilelatido.ene_flows import (COLUMNS, DATABASES_FOLDER, parse_title, pick_pairs, quarter_end,  # noqa: E402
                                   read_ene_csv, stock_rates, transitions)
from chilelatido.ine import ENE_PAGE, https, list_folder  # noqa: E402
from chilelatido.web import USER_AGENT, check_url  # noqa: E402

OUT = ROOT / "data" / "ine" / "ene_flows.csv"
STATE = ROOT / "data" / "ine" / "ene_flows_source.json"
FORMAT = 3  # bump when the output's columns change, so unchanged databases are read again (2: rates by sex;
#              3: margin-adjusted rates, columns ending in _adj)


def csv_files(session: requests.Session, years: int = 4) -> dict[tuple[int, int], str]:
    """(year, central month) -> CSV address, for the most recent ``years`` year folders."""
    folders = list_folder(ENE_PAGE, DATABASES_FOLDER, session)["folder"]
    by_year = sorted(((int(f["Titulo"].strip()), f["Id"]) for f in folders if f.get("Titulo", "").strip().isdigit()),
                     reverse=True)[:years]
    files = {}
    for year, folder in by_year:
        try:
            items = list_folder(ENE_PAGE, folder, session)["documento"]
        except (requests.RequestException, ValueError) as error:  # an older year's listing should not stop the run
            print(f"Could not list the {year} databases: {type(error).__name__}")
            continue
        for item in items:
            url = item.get("Url") or ""
            if ".csv" not in url.lower():
                continue
            key = parse_title(item.get("Titulo", ""))
            if key:
                files[key] = https(url)
    return files


def download(session: requests.Session, url: str) -> bytes | None:
    """One ENE database, or None when its header lacks the columns flows need (older files may not carry them); the
    header is read first so such a file is not downloaded in full."""
    with session.get(url, timeout=300, headers={"User-Agent": USER_AGENT}, stream=True) as response:
        if response.status_code != 200:
            raise RuntimeError(f"Download failed: status {response.status_code} for {url}")
        chunks = response.iter_content(1 << 20)
        first = b""
        for chunk in chunks:  # up to the end of the header line
            first += chunk
            if b"\n" in first or len(first) > 1 << 16:
                break
        line = first.split(b"\n", 1)[0].decode("utf-8-sig", errors="replace")
        sep = ";" if line.count(";") > line.count(",") else ","
        if not set(COLUMNS) <= {c.strip().strip('"').lower() for c in line.split(sep)}:
            return None
        return first + b"".join(chunks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quarters", type=int, default=28, help="calendar quarters of pairs to keep (default 28)")
    parser.add_argument("--years", type=int, default=8, help="year folders to list (default 8)")
    args = parser.parse_args(argv)
    session = requests.Session()
    files = csv_files(session, years=args.years)
    pairs = pick_pairs(files, quarters=args.quarters)
    if not pairs:
        print(f"No pairs of ENE databases three months apart among {len(files)} files.")
        return 1
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    known = state.get("files", {}) if state.get("format") == FORMAT and OUT.exists() else {}
    # Files without the needed columns, by address: skipped until INE replaces them.
    unusable = dict(state.get("unusable", {})) if state.get("format") == FORMAT else {}
    old = pd.read_csv(OUT, dtype={"month": str, "from_month": str}) if known else pd.DataFrame()

    def name(key):
        return f"{key[0]}-{key[1]:02d}"

    # Reuse the rows of pairs whose two files have not changed; compute the others.
    kept, todo = [], []
    for before, after in pairs:
        if any(unusable.get(name(k)) == files[k] for k in (before, after)):
            continue
        month, from_month = quarter_end(*after).strftime("%Y-%m-%d"), quarter_end(*before).strftime("%Y-%m-%d")
        row = old[(old["month"] == month) & (old["from_month"] == from_month)] if len(old) else old
        if len(row) and all(known.get(name(k), {}).get("url") == files[k] for k in (before, after)):
            kept.append(row.iloc[0].to_dict())
        else:
            todo.append((before, after))
    if not todo:
        print(f"ENE databases unchanged since {state.get('retrieved_at', '?')}; nothing to do.")
        return 0
    frames, sources = {}, {}
    for key in sorted({k for pair in todo for k in pair}):
        url = check_url(files[key])
        content = download(session, url)
        if content is None:
            print(f"{name(key)}: the database lacks the columns {COLUMNS}; pairs that need it are left out.")
            unusable[name(key)] = files[key]
            continue
        try:
            frame = read_ene_csv(content)
        except ValueError as error:
            print(f"{name(key)}: could not read the database ({error}); pairs that need it are left out.")
            unusable[name(key)] = files[key]
            continue
        frames[key] = frame
        rates = stock_rates(frame)
        sources[name(key)] = {"url": url, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        print(f"{name(key)}: {len(frame):,} people; unemployment {rates['unemployment_rate']:.2f}%, "
              f"employment rate {rates['employment_rate']:.2f}% (weighted, 15 and over)")
    rows = list(kept)
    for before, after in todo:
        if before not in frames or after not in frames:
            continue
        row = {"month": quarter_end(*after).strftime("%Y-%m-%d"), "from_month": quarter_end(*before).strftime("%Y-%m-%d")}
        row.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in transitions(frames[before], frames[after]).items()})
        for sex, label in ((2, "women"), (1, "men")):
            by_sex = transitions(frames[before], frames[after], sex=sex)
            row.update({f"{k}_{label}{adj}": round(by_sex[k + adj], 4) for k in ("e_to_u", "u_to_e") for adj in ("", "_adj")})
        rows.append(row)
    if not rows:
        print("No pair of usable ENE databases.")
        return 1
    table = pd.DataFrame(rows).sort_values("month").reset_index(drop=True)
    used = {name(k) for pair in pairs for k in pair}
    files_state = {k: v for k, v in {**known, **sources}.items() if k in used}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT, index=False)
    STATE.write_text(json.dumps({"retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "format": FORMAT, "files": dict(sorted(files_state.items())),
                                 "unusable": {k: v for k, v in sorted(unusable.items()) if k in used}}, indent=1) + "\n")
    shown = OUT.relative_to(ROOT) if OUT.is_relative_to(ROOT) else OUT
    print(f"Wrote {len(table)} pairs to {shown} ({len(kept)} kept, {len(rows) - len(kept)} computed):")
    print(table.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
