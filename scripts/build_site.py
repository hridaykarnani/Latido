"""Build the ChileLatido site from data/series, data/ine and registry/calendar.csv.

Usage:  python scripts/build_site.py [--out _site] [--series-dir data/series]
Writes index.html and one folder per section (actividad/, empleo/, inflacion/, mercados/,
internacional/, calendario/, metodos/), each page self-contained and in both languages.
No network access: it reads only the files that the bde workflow commits.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.site import build  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(ROOT / "_site"))
    parser.add_argument("--series-dir", default=str(ROOT / "data" / "series"))
    args = parser.parse_args(argv)
    path = build(args.series_dir, args.out)
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
