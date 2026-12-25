"""Update data/bcch/rpm.csv, the Banco Central's monetary policy statements: each regular meeting's date, decision,
vote and tone score (chilelatido.rpm), with the scored words in data/bcch/rpm_terms.csv.

Usage:  python scripts/pull_rpm.py [--seconds 600] [--refresh] [--docs]
Runs with the morning pull and task rpm. Tries the statement page of every month from chilelatido.rpm.START to the
current month (comunicado-rpm-<mes>-<año>), each archived under data/vintages/web/ before it is read. A month already
read is not read again unless the reader changed (FORMAT) or --refresh is given. A month without a statement is tried
again only while it is recent (the current and the previous two months), so a new meeting appears the evening it is
published. Then the documentation page (archived too): the statements it links as PDFs ("Comunicado RPM enero
2026.pdf", the current year's) are read for the months without a page. --docs also lists the page's links to
statements and minutes.
data/bcch/rpm_source.json records each statement read (address, SHA-256) and the months without one. Exit codes: 0
updated or unchanged, 1 the newest pages could not be read (the files are left as they were).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from chilelatido.rpm import (  # noqa: E402
    DOCS,
    START,
    matches,
    parse_statement,
    parse_statement_text,
    pdf_statement_text,
    statement_pdfs,
    statement_url,
    tone,
)
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import _decode, fetch  # noqa: E402

OUT = ROOT / "data" / "bcch" / "rpm.csv"
TERMS = ROOT / "data" / "bcch" / "rpm_terms.csv"
STATE = ROOT / "data" / "bcch" / "rpm_source.json"
FORMAT = 1  # bump when the reader or the dictionary changes: every statement is read again
RECENT = 2  # months before the current one whose missing statement is tried again
COLUMNS = ["date", "month", "action", "change_bp", "level", "unanimous", "dissent_bp", "hawkish", "dovish", "tone",
           "url"]


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"format": FORMAT, "found": {}, "missing": {}}


def load(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() else None


def months(today: pd.Timestamp) -> list[tuple[int, int]]:
    out = []
    for year in range(START, today.year + 1):
        for month in range(1, 13):
            if (year, month) > (today.year, today.month):
                break
            out.append((year, month))
    return out


def addresses(year: int, month: int) -> list[str]:
    url = statement_url(year, month)
    return [url, url.replace("-septiembre-", "-setiembre-")] if month == 9 else [url]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=600, help="stop trying new months after this many seconds")
    parser.add_argument("--refresh", action="store_true", help="read every statement again")
    parser.add_argument("--docs", action="store_true", help="also list the documentation page's links")
    args = parser.parse_args()
    started = time.monotonic()
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    state = load_state()
    if args.refresh or state.get("format") != FORMAT:
        print(f"Reader format {state.get('format')} -> {FORMAT}: every statement is read again." if not args.refresh
              else "Reading every statement again.")
        state = {"format": FORMAT, "found": {}, "missing": state.get("missing", {}) if not args.refresh else {}}
        rows, terms = {}, {}
    else:
        old, old_terms = load(OUT), load(TERMS)
        rows = {r["month"]: r for r in old.to_dict("records")} if old is not None else {}
        terms = ({k: g.drop(columns="month").to_dict("records") for k, g in old_terms.groupby("month")}
                 if old_terms is not None else {})
    today = pd.Timestamp(datetime.now(timezone.utc).date())
    recent = {(d.year, d.month) for d in pd.date_range(today - pd.DateOffset(months=RECENT), today, freq="MS")}
    recent.add((today.year, today.month))
    read = errors = 0
    out_of_time = False
    for year, month in months(today):
        key = f"{year}-{month:02d}"
        if key in state["found"] and key in rows:
            continue
        if key in state["missing"] and (year, month) not in recent:
            continue
        if time.monotonic() - started > args.seconds:
            out_of_time = True
            break
        statement = None
        for url in addresses(year, month):
            try:
                page = fetch(url, store, session, timeout=60)
            except requests.RequestException as exc:
                print(f"{key}: {type(exc).__name__}")
                errors += 1
                break
            time.sleep(0.4)
            if page.status != 200:
                continue
            statement = parse_statement(_decode(page.content), url)
            if statement is not None:
                break
        if statement is None:
            state["missing"][key] = today.strftime("%Y-%m-%d")
            continue
        keep(key, statement, page.content, rows, terms, state, today)
        read += 1
    # Statements published only as PDFs (most of 2026's): the documentation page links the current year's.
    try:
        docs = fetch(DOCS, store, session)
        pdfs = statement_pdfs(_decode(docs.content)) if docs.status == 200 else {}
    except requests.RequestException as exc:
        print(f"Documentation page: {type(exc).__name__}")
        docs, pdfs = None, {}
    if args.docs and docs is not None:
        list_links(docs)
    for key, url in sorted(pdfs.items()):
        if key in rows and (str(rows[key]["url"]) == url or ".pdf" not in str(rows[key]["url"])):
            continue  # read already, from its page or from this same PDF
        try:
            pdf = fetch(url, store, session, timeout=90)
        except requests.RequestException as exc:
            print(f"{key} PDF: {type(exc).__name__}")
            continue
        time.sleep(0.4)
        if pdf.status != 200 or pdf.content[:5] != b"%PDF-":
            print(f"{key} PDF: HTTP {pdf.status}, not a PDF")
            continue
        statement = parse_statement_text(pdf_statement_text(pdf.content), url)
        if statement is None:
            print(f"{key} PDF: no decision found")
            continue
        keep(key, statement, pdf.content, rows, terms, state, today)
        read += 1
    if errors and not rows:
        print("No statement could be read; files left as they were.")
        return 1
    write(rows, terms, state)
    if out_of_time:
        print(f"Stopped after {args.seconds:.0f} seconds: the remaining months are read on the next runs.")
    print(f"Read {read} statements this run, {len(rows)} in all"
          + (f", {min(rows)} to {max(rows)}." if rows else "."))
    summary(rows)
    return 0


def keep(key: str, statement, content: bytes, rows: dict, terms: dict, state: dict, today: pd.Timestamp) -> None:
    state["missing"].pop(key, None)
    hawkish, dovish, score = tone(statement.paragraphs)
    rows[key] = {"date": statement.date.strftime("%Y-%m-%d"), "month": key, "action": statement.action,
                 "change_bp": statement.change_bp, "level": statement.level,
                 "unanimous": {True: "yes", False: "no", None: ""}[statement.unanimous],
                 "dissent_bp": statement.dissent_bp, "hawkish": hawkish, "dovish": dovish,
                 "tone": round(score, 4), "url": statement.url}
    counted: dict[tuple, int] = {}
    for word, topic, sign in matches(statement.paragraphs):
        counted[(word, topic, sign)] = counted.get((word, topic, sign), 0) + 1
    terms[key] = [{"word": w, "topic": t, "sign": s, "count": c} for (w, t, s), c in sorted(counted.items())]
    state["found"][key] = {"url": statement.url, "sha256": hashlib.sha256(content).hexdigest(),
                           "read": today.strftime("%Y-%m-%d")}
    print(f"{key}: {statement.date:%Y-%m-%d} {statement.action} {statement.change_bp:+d} bp to {statement.level}%, "
          f"unanimous {statement.unanimous}, tone {score:+.2f} ({hawkish} hawkish, {dovish} dovish words)"
          + (" [PDF]" if statement.url.split("?")[0].endswith(".pdf") or ".pdf/" in statement.url else ""))


def write(rows: dict, terms: dict, state: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame([rows[k] for k in sorted(rows)], columns=COLUMNS)
    for col in ("change_bp", "hawkish", "dovish"):
        table[col] = table[col].astype(int)
    table["dissent_bp"] = table["dissent_bp"].astype("Int64")
    table.to_csv(OUT, index=False)
    flat = [{"month": k, **t} for k in sorted(terms) if k in rows for t in terms[k]]
    pd.DataFrame(flat, columns=["month", "word", "topic", "sign", "count"]).to_csv(TERMS, index=False)
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(table)} meetings) and {TERMS.relative_to(ROOT)} ({len(flat)} rows).")


def summary(rows: dict) -> None:
    """How the tone lines up with the decisions: its correlation with the change at the same meeting and the next."""
    if len(rows) < 6:
        return
    table = pd.DataFrame([rows[k] for k in sorted(rows)])
    table["next_bp"] = table["change_bp"].shift(-1)
    same = table["tone"].corr(table["change_bp"])
    nxt = table["tone"].corr(table["next_bp"])
    moved = table.dropna(subset=["next_bp"])
    moved = moved[moved["next_bp"] != 0]
    agree = ((moved["tone"] > 0) == (moved["next_bp"] > 0)).mean() if len(moved) else float("nan")
    print(f"Tone against the decisions: correlation {same:+.2f} with the same meeting's change, {nxt:+.2f} with the "
          f"next meeting's; at the {len(moved)} next meetings that moved the rate, the tone's sign matched the move's "
          f"{agree:.0%} of the time.")


def list_links(page) -> None:
    text = _decode(page.content)
    links = sorted(set(re.findall(r'href="([^"]*(?:minuta|comunicado|rpm)[^"]*)"', text, re.IGNORECASE)))
    print(f"Documentation page: HTTP {page.status}, {len(text):,} characters, {len(links)} links to statements or "
          "minutes:")
    for link in links[:60]:
        print("  ", link[:200])


if __name__ == "__main__":
    raise SystemExit(main())
