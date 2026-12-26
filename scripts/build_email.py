"""Build the weekly email, "Datos de la semana", from the site's data.

Usage:  python scripts/build_email.py [--date YYYY-MM-DD] [--out emails] [--site _site] [--no-images] [--force]

--date is the Saturday the email goes out (default: the Saturday on or before today in Santiago). The issue is written
to <out>/semana/<date>/ (chilelatido.mail.archive): the web copies, the emails with each reader's links as placeholders,
the charts as PNG and meta.json. The charts are drawn from the built site in --site (scripts/build_site.py) by headless
Chrome or Chromium through Playwright; with --no-images, or without a browser, the email goes without them and links
to them. Every email is checked first (chilelatido.mail.guard): a semicolon, a forecast of a policy decision or a
number missing from the week's figures stops the build (exit 1) unless --force. Nothing is sent: sending is a
separate step.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.mail import archive, guard
from chilelatido.mail.render import render, visible_text
from chilelatido.mail.weekly import WEB, build_weekly, latest_issue
from chilelatido.site.data import Data
from chilelatido.site.pages import santiago

KIND = "semana"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="the Saturday the email goes out, YYYY-MM-DD")
    parser.add_argument("--out", default=str(archive.EMAILS))
    parser.add_argument("--series-dir", default=str(ROOT / "data" / "series"))
    parser.add_argument("--calendar", default=str(ROOT / "registry" / "calendar.csv"))
    parser.add_argument("--site", default=str(ROOT / "_site"), help="the built site, to draw the charts from")
    parser.add_argument("--no-images", action="store_true")
    parser.add_argument("--force", action="store_true", help="write the issue even when a check fails")
    args = parser.parse_args(argv)

    now = datetime.now(UTC)
    today = santiago(now).date()
    issue = date.fromisoformat(args.date) if args.date else latest_issue(today).date()
    d = Data(args.series_dir, args.calendar, today=today)
    letters = {lang: build_weekly(d, lang, issue) for lang in ("es", "en")}
    stamp = issue.strftime("%Y-%m-%d")
    folder = archive.issue_dir(Path(args.out), KIND, stamp)

    drawn = {}
    site = Path(args.site)
    wanted = [(lang, p.page, p.cid) for lang, w in letters.items() for p in w.picks]
    if wanted and not args.no_images:
        if not (site / "index.html").exists():
            print(f"No built site in {site}: the charts are left out (run scripts/build_site.py first).")
        else:
            try:
                from chilelatido.mail.images import draw

                drawn = draw(site, wanted, folder / "img")
            except Exception as err:  # noqa: BLE001 - no browser here: the email goes without its charts
                print(f"Charts not drawn ({type(err).__name__}: {err}).")
    for lang, w in letters.items():
        for p in w.picks:
            path = drawn.get((lang, p.cid))
            if path is not None:
                p.image = f"{WEB}{stamp}/img/{path.name}"

    emails = {lang: render(w) for lang, w in letters.items()}
    webs = {lang: render(w, web_copy=True) for lang, w in letters.items()}
    checks = {}
    for lang, w in letters.items():
        allowed = w.strings()
        found = guard.problems(visible_text(emails[lang].html), allowed) + \
            guard.problems(emails[lang].text, allowed) + \
            guard.problems(visible_text(webs[lang].html), allowed, reader_copy=True)
        checks[lang] = sorted(set(found))
    meta = {
        "kind": KIND, "issue": stamp, "built": now.isoformat(timespec="seconds"),
        "data_as_of": d.current_as_of(),
        "subject": {lang: w.subject for lang, w in letters.items()},
        "preheader": {lang: w.preheader for lang, w in letters.items()},
        "web": {lang: w.web_url for lang, w in letters.items()},
        "charts": {lang: [p.cid for p in w.picks if p.image] for lang, w in letters.items()},
        "releases": {lang: [r.title for r in w.releases] for lang, w in letters.items()},
        "checks": checks,
        "sent": False,
    }
    failed = {lang: found for lang, found in checks.items() if found}
    if failed and not args.force:
        print(json.dumps({"checks": failed}, ensure_ascii=False, indent=2))
        print("A check failed: nothing written.")
        return 1
    written = archive.write_issue(folder, emails, webs, meta)
    print(f"Wrote {len(written)} files to {folder}")
    if os.environ.get("GITHUB_OUTPUT"):  # the mail workflow's send job reads which issue to send
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"issue={stamp}\n")
    print(f"Subject (es): {meta['subject']['es']}")
    print(f"Subject (en): {meta['subject']['en']}")
    print(f"Releases: {len(letters['es'].releases)}, charts: {len(meta['charts']['es'])}, "
          f"next week: {len(letters['es'].coming)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
