"""Labor market flows from INE's ENE microdata: data/ine/ene_flows.csv.

Usage:  python scripts/pull_ine_ene_flows.py [--quarters 8]
Runs in the bde workflow (task flows, and the morning pull). Lists the ENE databases on INE's employment page
(BASES DE DATOS, one folder per year), picks the CSV files three months apart that the flows need (the latest pair and
the pairs ending in March, June, September and December), and writes one row per pair: the weighted rates at which
people moved between employment, unemployment and inactivity, unadjusted and margin-adjusted (``_adj``; see
chilelatido.ene_flows).
The databases are about 38 MB each, too large for the raw archive, so data/ine/ene_flows_source.json records each
file's address, size and SHA-256 instead. When the listing has not changed, nothing is downloaded.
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

from chilelatido.ene_flows import (DATABASES_FOLDER, parse_title, pick_pairs, quarter_end, read_ene_csv,  # noqa: E402
                                   stock_rates, transitions)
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
    for _, folder in by_year:
        for item in list_folder(ENE_PAGE, folder, session)["documento"]:
            url = item.get("Url") or ""
            if ".csv" not in url.lower():
                continue
            key = parse_title(item.get("Titulo", ""))
            if key:
                files[key] = https(url)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quarters", type=int, default=12)
    args = parser.parse_args(argv)
    session = requests.Session()
    files = csv_files(session)
    pairs = pick_pairs(files, quarters=args.quarters)
    if not pairs:
        print(f"No pairs of ENE databases three months apart among {len(files)} files.")
        return 1
    needed = sorted({key for pair in pairs for key in pair})
    wanted = {f"{y}-{m:02d}": files[(y, m)] for y, m in needed}
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if OUT.exists() and state.get("format") == FORMAT and {k: v["url"] for k, v in state.get("files", {}).items()} == wanted:
        print(f"ENE databases unchanged since {state.get('retrieved_at', '?')}; nothing to do.")
        return 0
    frames, sources = {}, {}
    for (year, central) in needed:
        url = check_url(files[(year, central)])
        response = session.get(url, timeout=300, headers={"User-Agent": USER_AGENT})
        if response.status_code != 200:
            print(f"Download failed: status {response.status_code} for {url}")
            return 1
        frame = read_ene_csv(response.content)
        frames[(year, central)] = frame
        rates = stock_rates(frame)
        sources[f"{year}-{central:02d}"] = {"url": url, "bytes": len(response.content),
                                           "sha256": hashlib.sha256(response.content).hexdigest()}
        print(f"{year}-{central:02d}: {len(frame):,} people; unemployment {rates['unemployment_rate']:.2f}%, "
              f"employment rate {rates['employment_rate']:.2f}% (weighted, 15 and over)")
    rows = []
    for before, after in pairs:
        row = {"month": quarter_end(*after).strftime("%Y-%m-%d"), "from_month": quarter_end(*before).strftime("%Y-%m-%d")}
        row.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in transitions(frames[before], frames[after]).items()})
        for sex, label in ((2, "women"), (1, "men")):
            by_sex = transitions(frames[before], frames[after], sex=sex)
            row.update({f"{k}_{label}{adj}": round(by_sex[k + adj], 4) for k in ("e_to_u", "u_to_e") for adj in ("", "_adj")})
        rows.append(row)
    table = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT, index=False)
    STATE.write_text(json.dumps({"retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "format": FORMAT, "files": sources}, indent=1) + "\n")
    print(f"Wrote {len(table)} pairs to {OUT.relative_to(ROOT)}:")
    print(table.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
