"""Fetch official pages or files, archive them raw, and print a summary of each.

Usage:  python scripts/inspect_source.py URL [URL ...] [--find TEXT ...] [--max-chars N]
A URL written as POST:https://host/path|key=value&key2=value2 is POSTed as a form.
In the bde workflow (task inspect) the URLs come from INSPECT_URLS (space-separated) and
the --find texts from INSPECT_FIND (separated by |). Only the project's official hosts
are allowed; see chilelatido/web.py.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import check_url, fetch, summarize  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("urls", nargs="*")
    parser.add_argument("--find", action="append", default=[])
    parser.add_argument("--grep", action="append", default=[], help="regex to show in the raw document")
    parser.add_argument("--max-chars", type=int, default=6000)
    parser.add_argument("--vintages", default=str(ROOT / "data" / "vintages"))
    args = parser.parse_args(argv)
    urls = args.urls or os.environ.get("INSPECT_URLS", "").split()
    find = args.find or [f for f in os.environ.get("INSPECT_FIND", "").split("|") if f.strip()]
    grep = args.grep or [g for g in os.environ.get("INSPECT_GREP", "").split("||") if g.strip()]
    if not urls:
        print("No URLs given.")
        return 1
    store = VintageStore(args.vintages)
    session = requests.Session()
    failures = 0
    from urllib.parse import parse_qsl

    for spec in urls:
        url, form = spec, None
        if spec.startswith("POST:"):
            url, _, body = spec[5:].partition("|")
            form = dict(parse_qsl(body))
        try:
            check_url(url)
            print(summarize(fetch(url, store, session, form=form), args.max_chars, find, grep))
        except (ValueError, requests.RequestException) as exc:
            failures += 1
            print(f"== {spec}\nfailed: {type(exc).__name__}: {str(exc)[:300]}")
        print()
    return 1 if failures == len(urls) else 0


if __name__ == "__main__":
    sys.exit(main())
