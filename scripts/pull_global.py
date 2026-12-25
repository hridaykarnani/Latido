"""Read world market indicators: the VIX, the S&P 500 and bitcoin into data/licensed/, the US Treasury yields and the
Federal Reserve's broad dollar indices into data/fred/, the US Treasury's daily par yield curve into data/treasury/ (the
same yields as FRED's, posted the same afternoon instead of the next business day), and the Fed Board's excess bond
premium and the OFR's financial stress index into data/global/ (both public domain, for the financial conditions index).

Usage:  python scripts/pull_global.py [--licensed] [--public] [--root data] [--pause 0.35]
--licensed runs in the site workflow before the build: those files stay in its cache and are never committed, since
their owners license the data (chilelatido.globalmarkets). --public runs with the morning pull and task global: the
Federal Reserve series and Treasury's curve are public domain, archived raw under data/vintages/web/ and committed.
With neither flag, both.
Each source is read on its own: one that fails leaves its file as it was and the others go on. Bitcoin's candles come
in pages of 300 days: the first run reads the whole history, later runs the last few days.
Exit codes: 0 when at least one source was read, 1 when every source asked for failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.globalmarkets import (  # noqa: E402
    BITCOIN_START, EBP_URL, FRED_IDS, FRED_URL, OFR_FSI_URL, PUBLIC, SOURCES, VIX_URL, candle_windows, coinbase_url,
    completed_days, parse_candles, parse_ebp, parse_fred, parse_ofr_fsi, parse_vix, utc_today,
)
from chilelatido.markets import merge_closes, read_closes, read_meta, write_closes  # noqa: E402
from chilelatido import treasury  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import USER_AGENT, check_url, fetch  # noqa: E402


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get(session: requests.Session, url: str) -> requests.Response:
    """GET a licensed source (not archived: its address, size and SHA-256 go in the JSON beside the file)."""
    return session.get(check_url(url), headers={"User-Agent": USER_AGENT}, timeout=60)


def meta_for(source, urls: list[str], bodies: list[bytes]) -> dict:
    return {"source": source.name, "updated": stamp(),
            "files": [{"url": u, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for u, b in zip(urls, bodies)]}


def report(key: str, series: pd.Series) -> str:
    return f"{key}: {len(series):,} days to {series.index[-1].date()}, latest {series.iloc[-1]:,.2f}"


def pull_vix(session, root: Path) -> str:
    source = SOURCES["vix"]
    answer = get(session, VIX_URL)
    if answer.status_code != 200:
        raise RuntimeError(f"Cboe answered HTTP {answer.status_code}")
    series = parse_vix(answer.text)
    write_closes(series, root / "licensed" / f"{source.key}.csv", meta_for(source, [VIX_URL], [answer.content]))
    posted = (getattr(answer, "headers", None) or {}).get("Last-Modified")  # measures how early Cboe updates it
    return report("VIX", series) + (f"; file updated {posted}" if posted else "")


def pull_sp500(session, root: Path) -> str:
    source = SOURCES["sp500"]
    url = FRED_URL.format(series=FRED_IDS["sp500"])
    answer = get(session, url)
    if answer.status_code != 200:
        raise RuntimeError(f"FRED answered HTTP {answer.status_code}")
    path = root / "licensed" / f"{source.key}.csv"
    old = read_closes(path) if read_meta(path).get("source") == source.name else None
    series = merge_closes(old, parse_fred(answer.text, "sp500"))  # FRED keeps ten years: older saved days stay
    write_closes(series, path, meta_for(source, [url], [answer.content]))
    return report("S&P 500", series)


def pull_bitcoin(session, root: Path, pause: float) -> str:
    source = SOURCES["bitcoin"]
    path = root / "licensed" / f"{source.key}.csv"
    old = read_closes(path) if read_meta(path).get("source") == source.name else None
    today = utc_today()
    start = (old.index[-1].date() - timedelta(days=5)) if old is not None else BITCOIN_START
    urls, bodies, parts = [], [], []
    for left, right in candle_windows(start, today):
        url = coinbase_url(left, right)
        answer = get(session, url)
        if answer.status_code != 200:
            raise RuntimeError(f"Coinbase answered HTTP {answer.status_code} for {left} to {right}")
        urls.append(url)
        bodies.append(answer.content)
        parts.append(parse_candles(answer.content))
        time.sleep(pause)
    fresh = pd.concat([p for p in parts if len(p)]).sort_index()
    fresh = completed_days(fresh[~fresh.index.duplicated(keep="last")], today)
    series = merge_closes(old, fresh)
    meta = meta_for(source, urls[-3:], bodies[-3:])  # the newest pages are enough to say what was read
    meta["pages"] = len(urls)
    write_closes(series, path, meta)
    return report("Bitcoin", series)


def pull_fred_public(session, root: Path, key: str) -> str:
    source = SOURCES[key]
    url = FRED_URL.format(series=FRED_IDS[key])
    answer = fetch(url, VintageStore(root / "vintages"), session)
    if answer.status != 200:
        raise RuntimeError(f"FRED answered HTTP {answer.status}")
    series = parse_fred(answer.content.decode("utf-8"), key)
    out = root / "fred" / f"{source.key}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = series.rename("value").to_frame().to_csv(date_format="%Y-%m-%d", lineterminator="\n")
    if not out.exists() or out.read_text() != text:
        out.write_text(text)
        out.with_suffix(".json").write_text(json.dumps({"source": source.name, "series": FRED_IDS[key], "url": url,
                                                        "updated": stamp(), "rows": len(series)}, indent=1) + "\n")
    return report(FRED_IDS[key], series)


def write_global(frame: pd.DataFrame, root: Path, name: str, meta: dict) -> bool:
    """data/global/<name>.csv (date and the frame's columns) and its JSON, rewritten only when the numbers changed."""
    out = root / "global" / f"{name}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = frame.to_csv(date_format="%Y-%m-%d", lineterminator="\n", float_format="%.6g")
    if out.exists() and out.read_text() == text:
        return False
    out.write_text(text)
    out.with_suffix(".json").write_text(json.dumps({**meta, "updated": stamp(), "rows": len(frame)}, indent=1) + "\n")
    return True


def pull_ebp(session, root: Path) -> str:
    answer = fetch(EBP_URL, VintageStore(root / "vintages"), session)
    if answer.status != 200:
        raise RuntimeError(f"the Fed Board answered HTTP {answer.status}")
    frame = parse_ebp(answer.content.decode("utf-8-sig"))
    changed = write_global(frame, root, "ebp", {"source": "Federal Reserve Board, excess bond premium (FEDS Notes)",
                                                "url": EBP_URL, "posted": answer.last_modified})
    last = frame.index[-1]
    return (f"EBP: {len(frame):,} months to {last:%Y-%m}, latest {frame['ebp'].iloc[-1]:.2f} "
            f"(GZ spread {frame['gz_spread'].iloc[-1]:.2f}){'' if changed else ', unchanged'}")


def pull_ofr_fsi(session, root: Path) -> str:
    answer = fetch(OFR_FSI_URL, VintageStore(root / "vintages"), session)
    if answer.status != 200:
        raise RuntimeError(f"the OFR answered HTTP {answer.status}")
    frame = parse_ofr_fsi(answer.content.decode("utf-8-sig"))
    changed = write_global(frame, root, "ofr_fsi", {"source": "Office of Financial Research, OFR Financial Stress Index",
                                                    "url": OFR_FSI_URL, "posted": answer.last_modified})
    return (f"OFR FSI: {len(frame):,} days to {frame.index[-1].date()}, latest {frame['fsi'].iloc[-1]:.2f}"
            f"{'' if changed else ', unchanged'}")


def pull_treasury(session, root: Path, today=None) -> str:
    """This month's and last month's feeds of Treasury's daily par yield curve, merged into data/treasury/."""
    today = today or datetime.now(timezone.utc).date()
    store = VintageStore(root / "vintages")
    parts, feeds = [], []
    for month in treasury.months_to_read(today):
        url = treasury.feed_url(month)
        answer = fetch(url, store, session)
        if answer.status != 200:
            raise RuntimeError(f"Treasury answered HTTP {answer.status} for {month:%Y-%m}")
        frame = treasury.parse_feed(answer.content) if b"<entry" in answer.content else None
        if frame is not None:
            parts.append(frame)
        feeds.append({"url": url, "last_modified": answer.last_modified, "days": 0 if frame is None else len(frame)})
    if not parts:
        raise RuntimeError("the Treasury feeds had no days")
    folder = root / "treasury"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "par_yields.csv"
    frame = treasury.merge(treasury.read(path), pd.concat(parts))
    before = path.read_text() if path.exists() else ""
    treasury.write(frame, path)
    if path.read_text() != before:
        (folder / "source.json").write_text(json.dumps(
            {"source": "US Treasury, Daily Treasury Par Yield Curve Rates", "updated": stamp(), "feeds": feeds,
             "rows": len(frame)}, indent=1) + "\n")
    last = frame.dropna(subset=["10y"]).iloc[-1]
    return (f"Treasury par curve: {len(frame)} days to {frame.index[-1].date()}, 2y {last['2y']:.2f}%, "
            f"10y {last['10y']:.2f}%, posted {last['posted']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--licensed", action="store_true", help="the VIX, the S&P 500 and bitcoin (data/licensed/)")
    parser.add_argument("--public", action="store_true", help="the Federal Reserve's series (data/fred/)")
    parser.add_argument("--root", default=str(ROOT / "data"))
    parser.add_argument("--pause", type=float, default=0.35, help="seconds between Coinbase pages")
    args = parser.parse_args(argv)
    both = not args.licensed and not args.public
    root = Path(args.root)
    session = requests.Session()
    jobs = []
    if args.licensed or both:
        jobs += [("VIX (Cboe)", lambda: pull_vix(session, root)),
                 ("S&P 500 (FRED)", lambda: pull_sp500(session, root)),
                 ("Bitcoin (Coinbase)", lambda: pull_bitcoin(session, root, args.pause))]
    if args.public or both:
        jobs += [(f"{FRED_IDS[k]} (FRED)", lambda k=k: pull_fred_public(session, root, k)) for k in PUBLIC]
        jobs += [("EBP (Fed Board)", lambda: pull_ebp(session, root)),
                 ("OFR FSI (OFR)", lambda: pull_ofr_fsi(session, root))]
        jobs += [("Treasury par yield curve", lambda: pull_treasury(session, root))]
    done = 0
    for name, job in jobs:
        try:
            print(job())
            done += 1
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            print(f"{name}: {type(exc).__name__}: {exc}. The file was left as it was.")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
