"""Issued emails and their web copies.

Each issue is kept in the repository under emails/<kind>/<date>/ (kind "semana" for the weekly), as it went out, so
the web copy and the sending step use the same text and the archive does not change when data are revised later:

- index.html and en/index.html: the web copies (the email with the site's address in the readers' links);
- mail-es.html, mail-en.html, mail-es.txt and mail-en.txt: the emails, with each reader's links as placeholders;
- img/<chart>-<lang>.png: the charts, linked from both;
- meta.json: subjects, preheaders, the charts and the checks' result.

``publish`` copies the web copies and images to the built site under correo/ (scripts/build_site.py calls it).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAILS = ROOT / "emails"
WEB_FILES = ("index.html",)  # the web copy, at <date>/ and <date>/en/


def issue_dir(root: Path, kind: str, issue: str) -> Path:
    return Path(root) / kind / issue


def write_issue(folder: Path, emails: dict, webs: dict, meta: dict) -> list[Path]:
    """Write one issue: ``emails`` and ``webs`` map a language to its rendered email (chilelatido.mail.render)."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for lang, rendered in emails.items():
        for suffix, body in (("html", rendered.html), ("txt", rendered.text)):
            path = folder / f"mail-{lang}.{suffix}"
            path.write_text(body, encoding="utf-8")
            written.append(path)
    for lang, rendered in webs.items():
        target = folder / ("index.html" if lang == "es" else f"{lang}/index.html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered.html, encoding="utf-8")
        written.append(target)
    path = folder / "meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    written.append(path)
    return written


def publish(emails_root: str | Path, site_out: str | Path) -> list[Path]:
    """Copy every issue's web copies and images to <site>/correo/<kind>/<date>/. The emails' own files (with the
    placeholders) and meta.json stay in the repository."""
    emails_root, site_out = Path(emails_root), Path(site_out)
    copied: list[Path] = []
    if not emails_root.exists():
        return copied
    for meta in sorted(emails_root.glob("*/*/meta.json")):
        folder = meta.parent
        target = site_out / "correo" / folder.parent.name / folder.name
        for source in [folder / "index.html", *folder.glob("*/index.html"), *folder.glob("img/*.png")]:
            if not source.is_file():
                continue
            dest = target / source.relative_to(folder)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            copied.append(dest)
    return copied
