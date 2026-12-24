"""Keep the site's IMACEC estimates as they are made, for a real-time record (chilelatido.site.nowcast).

Usage:  python research/imacec_nowcast/record_nowcast.py [--data data] [--calendar registry/calendar.csv]
Not run by any workflow while the estimate is off the site.
Appends one row per target and stage to data/nowcast/estimates.csv when the estimate for the month is new or has
changed (the inputs were revised): recorded (UTC date), month, target, stage, estimate and the EEE median. Never edits
or removes a row. No network access.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from chilelatido.site.data import Data  # noqa: E402
from chilelatido.site.fmt import _ok  # noqa: E402
from chilelatido.site.nowcast import STAGES, TARGETS, imacec_nowcast  # noqa: E402

FIELDS = ["recorded", "month", "target", "stage", "estimate", "eee"]


def latest(path: Path) -> dict:
    """The last recorded estimate for each (month, target, stage)."""
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {(r["month"], r["target"], r["stage"]): r["estimate"] for r in csv.DictReader(handle)}


def record(data: Path, calendar: Path | None, out: Path, today: str | None = None) -> list[dict]:
    n = imacec_nowcast(Data(data / "series", calendar))
    if n is None:
        return []
    seen = latest(out)
    month = n.month.strftime("%Y-%m-%d")
    day = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = []
    for target in TARGETS:
        for stage in STAGES:
            value = n.estimates[(target, stage)]
            if not _ok(value):
                continue
            text = f"{value:.3f}"
            if seen.get((month, target, stage)) == text:
                continue
            eee = n.survey[target]
            rows.append({"recorded": day, "month": month, "target": target, "stage": stage, "estimate": text,
                         "eee": f"{eee:.1f}" if _ok(eee) else ""})
    if rows:
        out.parent.mkdir(parents=True, exist_ok=True)
        new = not out.exists()
        with out.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            if new:
                writer.writeheader()
            writer.writerows(rows)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default=str(ROOT / "data"))
    parser.add_argument("--calendar", default=str(ROOT / "registry" / "calendar.csv"))
    args = parser.parse_args()
    data = Path(args.data)
    calendar = Path(args.calendar) if Path(args.calendar).exists() else None
    rows = record(data, calendar, data / "nowcast" / "estimates.csv")
    for r in rows:
        print(f"{r['month'][:7]} {r['target']} {r['stage']}: {r['estimate']} (EEE {r['eee'] or '-'})")
    if not rows:
        print("No new estimate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
