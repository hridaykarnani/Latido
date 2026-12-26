"""Read the IMF's World Economic Outlook from its DataMapper API into data/imf/: one CSV per indicator (year, then a
column per economy in chilelatido.imf.COUNTRIES) and source.json with the edition and its first projection year. Also,
once, the IMF's financial conditions index for Chile from the April 2017 GFSR's figure data (fci_chile.csv and
fci_source.json).

Usage:  python scripts/pull_imf.py [--root data]
Runs with the morning pull and task imf. Each raw answer is archived under data/vintages/web/ before it is read. The
WEO changes in April and October (with updates of a few headline figures in between), so most runs change nothing:
a file is rewritten only when its numbers change. Exit codes: 0 when every indicator was read, 1 otherwise (the files
that were read are still written).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from chilelatido.imf import (API, API_V2, COUNTRIES, GFSR_FCI_NAME, GFSR_FCI_URL, INDICATORS, edition,  # noqa: E402
                             group_codes, listing, parse_gfsr_fci, parse_values)
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import fetch  # noqa: E402


def get(url: str, store: VintageStore, session: requests.Session) -> bytes:
    answer = fetch(url, store, session)
    if answer.status != 200:
        raise RuntimeError(f"HTTP {answer.status} for {url}")
    return answer.content


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT / "data"))
    args = parser.parse_args(argv)
    root = Path(args.root)
    out = root / "imf"
    out.mkdir(parents=True, exist_ok=True)
    store = VintageStore(root / "vintages")
    session = requests.Session()
    try:
        groups = [listing(get(f"{API}/groups", store, session), "groups"),
                  listing(get(f"{API}/regions", store, session), "regions")]
        name, first_projection = edition(get(f"{API}/indicators", store, session))
        try:  # the v2 listing says which year the projections start
            name2, year2 = edition(get(f"{API_V2}/indicators", store, session))
            first_projection = year2 or first_projection
            name = name2 or name
        except (RuntimeError, ValueError, requests.RequestException) as exc:
            print(f"v2 indicators: {type(exc).__name__}: {exc}")
    except (RuntimeError, ValueError, requests.RequestException) as exc:
        print(f"IMF listings: {type(exc).__name__}: {exc}. Nothing was written.")
        return 1
    found = group_codes(groups)
    codes = {site: (imf or found[site]) for site, imf, *_ in COUNTRIES}
    print(f"WEO {name}, projections from {first_projection}. Groups: "
          + ", ".join(f"{k}={v}" for k, v in found.items()))
    read, changed = 0, []
    for indicator, _es, en, low, high, _dec in INDICATORS:
        url = f"{API}/{indicator}"
        try:
            frame = parse_values(get(url, store, session), indicator, codes, low, high)
        except (RuntimeError, ValueError, requests.RequestException) as exc:
            print(f"{indicator}: {type(exc).__name__}: {exc}. Its file was left as it was.")
            continue
        read += 1
        missing = [c for c in codes if c not in frame]
        text = frame.round(4).to_csv(lineterminator="\n")
        path = out / f"{indicator}.csv"
        if not path.exists() or path.read_text() != text:
            path.write_text(text)
            changed.append(indicator)
        chile = frame["CHL"].dropna()
        shown = ", ".join(f"{y}: {chile[y]:,.1f}" for y in chile.index if first_projection and
                          first_projection - 2 <= y <= first_projection + 1)
        print(f"{indicator} ({en}): {frame.shape[1]} economies, {frame.index[0]}-{frame.index[-1]}"
              + (f", none for {', '.join(missing)}" if missing else "") + f". Chile {shown}")
    meta = {"edition": name, "first_projection": first_projection, "groups": found,
            "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "api": API}
    old = json.loads((out / "source.json").read_text()) if (out / "source.json").exists() else {}
    if changed or {k: old.get(k) for k in ("edition", "first_projection", "groups")} != \
            {k: meta[k] for k in ("edition", "first_projection", "groups")}:
        (out / "source.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(f"{read} of {len(INDICATORS)} indicators read; changed: {', '.join(changed) or 'none'}.")
    fci_ok = pull_fci(out, store, session)
    return 0 if read == len(INDICATORS) and fci_ok else 1


def pull_fci(out: Path, store: VintageStore, session: requests.Session) -> bool:
    """The IMF's financial conditions index for Chile (GFSR April 2017, Figure 3.2: January 1999 to June 2016), for
    the comparison on Mercados, Condiciones financieras. A published figure does not change, so it is read only while
    data/imf/fci_chile.csv is missing."""
    path = out / "fci_chile.csv"
    if path.exists():
        return True
    try:
        raw = get(GFSR_FCI_URL, store, session)
        series = parse_gfsr_fci(raw)
    except (RuntimeError, ValueError, requests.RequestException) as exc:
        print(f"IMF FCI: {type(exc).__name__}: {exc}. Nothing was written.")
        return False
    import hashlib

    path.write_text(series.round(6).to_csv(lineterminator="\n"))
    meta = {"source": GFSR_FCI_NAME, "url": GFSR_FCI_URL, "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "first": series.index[0].strftime("%Y-%m"),
            "last": series.index[-1].strftime("%Y-%m"), "note": "standard deviations, higher is tighter",
            "read": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "fci_source.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(f"IMF FCI for Chile: {len(series)} months, {meta['first']} to {meta['last']}.")
    return True


if __name__ == "__main__":
    sys.exit(main())
