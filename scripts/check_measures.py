"""Rebuild each house measure and compare it with what the site shows.

Usage:  python scripts/check_measures.py [--data data] [--out checks.json] [--strict]
Runs measures/<name>/build.py for every folder, compares each value listed in its check.json
with chilelatido.site.measures.site_measures (same date, difference within the tolerance) and
runs the folder's benchmarks against published figures. Writes the results as JSON (the Métodos
page shows them) and prints a GitHub Actions warning for each mismatch. Exit code 0, or 1 with
--strict when something does not match. No network access.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.site.data import Data  # noqa: E402
from chilelatido.site.measures import site_measures  # noqa: E402

MEASURES = ROOT / "measures"


def load(path: Path):
    sys.path.insert(0, str(path.parents[1]))
    spec = importlib.util.spec_from_file_location(f"measure_{path.parent.name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare(site: dict | None, rebuilt: dict | None, tolerance: float) -> str:
    if site is None and rebuilt is None:
        return "skipped"  # no data for it yet
    if site is None or rebuilt is None or site["date"] != rebuilt["date"]:
        return "mismatch"
    return "ok" if abs(site["value"] - rebuilt["value"]) <= tolerance else "mismatch"


def check(data_root: Path, measures_root: Path = MEASURES, calendar: Path | None = None) -> dict:
    site = site_measures(Data(data_root / "series", calendar))
    results, benchmarks = [], []
    for build_py in sorted(measures_root.glob("*/build.py")):
        folder = build_py.parent
        config = json.loads((folder / "check.json").read_text(encoding="utf-8"))
        module = load(build_py)
        rebuilt = module.build(data_root)
        for key in config["measures"]:
            status = compare(site.get(key), rebuilt.get(key), config.get("tolerance", 1e-6))
            results.append({"folder": folder.name, "title_es": config["title_es"], "title_en": config["title_en"],
                            "key": key, "status": status, "site": site.get(key), "rebuilt": rebuilt.get(key)})
        if hasattr(module, "benchmarks"):
            for item in module.benchmarks(data_root):
                if item:
                    benchmarks.append({"folder": folder.name, **item})
    ok = all(r["status"] != "mismatch" for r in results) and all(b["ok"] for b in benchmarks)
    return {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": ok,
            "results": results, "benchmarks": benchmarks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", default=str(ROOT / "data"))
    parser.add_argument("--out", help="write the results as JSON")
    parser.add_argument("--strict", action="store_true", help="exit 1 on any mismatch")
    args = parser.parse_args(argv)
    report = check(Path(args.data), calendar=ROOT / "registry" / "calendar.csv")
    for r in report["results"]:
        value = r["rebuilt"]["value"] if r["rebuilt"] else float("nan")
        print(f"{r['status']:8} {r['folder']:22} {r['key']:30} {value:12.4f}")
        if r["status"] == "mismatch":
            print(f"::warning title=Measure check::{r['folder']}/{r['key']}: site {r['site']} rebuilt {r['rebuilt']}")
    for b in report["benchmarks"]:
        print(f"{'ok' if b['ok'] else 'MISMATCH':8} benchmark {b['folder']}: ours {b['ours']:.3f}, published "
              f"{b['official']:.3f} ({b['date']})")
        if not b["ok"]:
            print(f"::warning title=Benchmark check::{b['folder']}: {b['label_en']} ({b['ours']:.3f} vs {b['official']:.3f})")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("All measures match." if report["ok"] else "Some measures do not match.")
    return 1 if args.strict and not report["ok"] else 0


if __name__ == "__main__":
    sys.exit(main())
