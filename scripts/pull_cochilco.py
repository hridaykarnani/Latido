"""Read copper's LME prices from Cochilco into data/cochilco/ (chilelatido.cochilco).

Usage:  python scripts/pull_cochilco.py [--root data] [--since 2024-01] [--seconds 240] [--pause 1]
The monthly summaries give every trading day of each month since --since, each read once. Each day's La Rueda is read
once for the months no summary covers (this month, last month until its summary is out, and months whose summary is
missing from the listing or in a layout the reader refuses), newest first, so a new day costs one download of about
160 KB and a gap fills in over a few runs. The raw PDFs go to the vintage archive. data/cochilco/source.json lists each file read
with its address, size, SHA-256 and the PDF's own creation date (when Cochilco made it), which is how the site knows
when La Rueda comes out. Runs with the morning pull, the evening pull and task cochilco.
Exit codes: 0 when the listing was read, 1 when it could not be (the file is left as it was).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido import cochilco  # noqa: E402
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import fetch, pdf_created, pdf_text  # noqa: E402

FORMAT = 2  # bump when the readers change: every file is read again (2: monthly rows matched by price ratio)


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_source(path: Path) -> dict:
    try:
        meta = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return {"files": {}}
    return meta if meta.get("format") == FORMAT else {"files": {}}


def read_pdf(url: str, store: VintageStore, session) -> tuple[str, dict]:
    answer = fetch(url, store, session)
    if answer.status != 200 or answer.content[:5] != b"%PDF-":
        raise RuntimeError(f"{url} answered HTTP {answer.status} ({answer.content_type})")
    text = "\n".join(pdf_text(answer.content))
    info = {"bytes": len(answer.content), "sha256": hashlib.sha256(answer.content).hexdigest(),
            "created": pdf_created(answer.content), "read": stamp()}
    return text, info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT / "data"))
    parser.add_argument("--since", default="2024-01", help="first month to read (YYYY-MM)")
    parser.add_argument("--seconds", type=float, default=240, help="time budget for the PDFs")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between files")
    args = parser.parse_args(argv)
    root = Path(args.root)
    folder = root / "cochilco"
    folder.mkdir(parents=True, exist_ok=True)
    out, source_path = folder / "copper.csv", folder / "source.json"
    store = VintageStore(root / "vintages")
    session = requests.Session()
    source = load_source(source_path)
    files: dict = source.get("files", {})
    since = date.fromisoformat(args.since + "-01")
    started = time.monotonic()

    try:
        monthly_page = fetch(cochilco.MONTHLY_LISTING, store, session)
        daily_page = fetch(cochilco.LISTING, store, session)
    except requests.RequestException as exc:
        print(f"Cochilco's listings could not be read: {type(exc).__name__}. The file was left as it was.")
        return 1
    if monthly_page.status != 200 or daily_page.status != 200:
        print(f"Cochilco's listings answered HTTP {monthly_page.status} and {daily_page.status}. The file was left as it was.")
        return 1
    months = [(m, u) for m, u in cochilco.monthly_links(monthly_page.content.decode("utf-8", "replace")) if m >= since]
    days = cochilco.daily_links(daily_page.content.decode("utf-8", "replace"))
    print(f"Listings: {len(months)} monthly summaries since {since:%Y-%m}, {len(days)} daily bulletins "
          f"(newest {days[0][0] if days else 'none'}).")

    frame = cochilco.read(out)
    new_rows, problems, read_count = [], [], 0
    jobs = [("mensual", m, u) for m, u in months]
    covered = {(m.year, m.month) for m, u in months if files.get(u, {}).get("ok")}  # summaries read before
    pending = {(m.year, m.month) for m, u in months if u not in files}  # a refused file waits for a new FORMAT
    # Summaries not read yet come first. Days of months without a readable summary (this month, a month whose summary
    # is late, missing from the listing or in a layout the reader refuses) come from each day's Rueda, newest first.
    days_needed = [(d, u) for d, u in days if d >= since and (d.year, d.month) not in covered]
    jobs = [j for j in jobs if (j[1].year, j[1].month) in pending] + [("diaria", d, u) for d, u in days_needed]
    for kind, when, url in jobs:
        if url in files:
            continue  # read before, or refused by this FORMAT of the readers
        if kind == "diaria" and (when.year, when.month) in covered:
            continue  # a summary read earlier in this run covers the day
        if time.monotonic() - started > args.seconds:
            print("Time budget spent: the rest waits for the next run.")
            break
        try:
            text, info = read_pdf(url, store, session)
            read_count += 1
            if kind == "mensual":
                part = cochilco.parse_monthly(text)
                info.update(kind=kind, month=f"{when:%Y-%m}", days=len(part), ok=True)
                new_rows.append(part)
                covered.add((when.year, when.month))
            else:
                row = cochilco.parse_rueda(text)
                info.update(kind=kind, day=f"{when}", ok=True)
                if row is None:
                    info["closed"] = True
                else:
                    if row["date"].date() != when:
                        raise ValueError(f"the bulletin listed as {when} is dated {row['date'].date()}")
                    new_rows.append(pd.DataFrame([row]).set_index("date"))
            files[url] = info
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            problems.append(f"{url}: {type(exc).__name__}: {exc}")
            files[url] = {"kind": kind, "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300], "read": stamp()}
        time.sleep(args.pause)

    if new_rows:
        frame = cochilco.merge(frame, pd.concat(new_rows))
        cochilco.write(frame, out)
    days_read = {u: i for u, i in files.items() if i.get("kind") == "diaria" and i.get("created")}
    source_path.write_text(json.dumps({
        "source": "Comisión Chilena del Cobre (Cochilco), La Rueda and the monthly summary of LME prices",
        "format": FORMAT, "updated": stamp(), "rows": 0 if frame is None else len(frame),
        "latest_daily_created": sorted((i["day"], i["created"]) for i in days_read.values())[-5:],
        "files": files}, ensure_ascii=False, indent=1) + "\n")
    for problem in problems[:10]:
        print(problem)
    if frame is None or frame.empty:
        print("No copper prices yet.")
        return 0 if not problems else 1
    last = frame.iloc[-1]
    print(f"Cochilco copper: {len(frame)} days from {frame.index[0].date()} to {frame.index[-1].date()}, "
          f"latest cash {last['cash_clb']:.3f} cents a pound ({last['kind']}), {read_count} files read, "
          f"{len(problems)} problems.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
