"""Update data/bcch/rpm.csv, the Banco Central's monetary policy meetings since 2015: each meeting's date, decision,
vote, the tone of its statement and minutes and the options its minutes say were weighed (chilelatido.rpm), with every
scored word in data/bcch/rpm_terms.csv and the words of the text each was read from in data/bcch/rpm_phrases.csv.

Usage:  python scripts/pull_rpm.py [--seconds 900] [--pause 5] [--refresh] [--docs]
        python scripts/pull_rpm.py --rescore ARCHIVE
Runs with the morning pull and task rpm. First the documentation page's year filter, one answer per year from
chilelatido.rpm.DOCS_START (the current and previous years on every run, earlier years once): each meeting's date and
the links to its statement and minutes. Then each meeting's statement (its PDF, or the comunicado-rpm page when the row
has no statement link) and minutes, each read once: a document is read again only when its link changes, when the
reader changes (FORMAT) or with --refresh. Minutes come out one or two weeks after the meeting, so a meeting may have a
statement and no minutes yet. Every answer and file is archived under data/vintages/web/ before it is read.
data/bcch/rpm_source.json records the years read and each document's link and SHA-256. --docs also prints the meetings
each year lists. Requests to the Banco Central's site are spaced by --pause seconds: its bot check answers a fast run of
requests with a script challenge instead of the document (December 25, 2026). The reader does not try to get past it: on
the first such answer it stops asking for the rest of the run and keeps what it read, so the history fills in over the
next runs. --rescore ARCHIVE scores every meeting again from the documents in a vintage archive (the root of
data/vintages or of a clone of the private archive repository), with no request to the Banco Central: after a change to
the dictionary, bump FORMAT, rescore and commit, and the pulls keep what it wrote (it records this FORMAT). Exit codes:
0 updated or unchanged, 1 nothing could be read (the files are left as they were).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
import requests

from chilelatido.rpm import (
    DOCS_START,
    PAGES_START,
    Meeting,
    by_theme,
    docs_year_url,
    matches,
    minutes_options,
    minutes_sentences,
    parse_docs,
    parse_statement,
    parse_statement_text,
    pdf_text,
    phrases,
    statement_url,
    theme,
    tone,
)
from chilelatido.vintage import VintageStore
from chilelatido.web import Fetched, _decode, fetch

OUT = ROOT / "data" / "bcch" / "rpm.csv"
TERMS = ROOT / "data" / "bcch" / "rpm_terms.csv"
QUOTES = ROOT / "data" / "bcch" / "rpm_phrases.csv"  # every scored word as the words of the text it was read from
STATE = ROOT / "data" / "bcch" / "rpm_source.json"
FORMAT = 4  # bump when the reader or the dictionary changes: every document is read again (or --rescore)
READER = 2  # bump when only the statement's parser learns a new layout: statements it failed on are tried again
CHALLENGE = b"_Incapsula_Resource"  # the bot check's script, in place of the document
COLUMNS = ["date", "action", "change_bp", "level", "unanimous", "dissent_bp", "hawkish", "dovish", "tone",
           "tone_inflation", "tone_activity", "tone_slack", "tone_policy", "url", "minutes_hawkish", "minutes_dovish",
           "minutes_tone", "minutes_url", "options"]
TERM_COLUMNS = ["date", "source", "word", "topic", "theme", "sign", "count"]
QUOTE_COLUMNS = ["date", "source", "sign", "phrase"]


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"format": FORMAT, "years": {}, "statements": {}, "minutes": {}}


def load_rows() -> tuple[dict, dict]:
    rows, terms = {}, {}
    if OUT.exists():
        frame = pd.read_csv(OUT, dtype={"date": str})
        if "date" in frame and "tone_inflation" in frame:  # the format-2 file
            rows = {r["date"]: {k: (None if pd.isna(v) else v) for k, v in r.items()} for r in frame.to_dict("records")}
    if TERMS.exists() and rows:
        frame = pd.read_csv(TERMS, dtype={"date": str})
        if "source" in frame:
            for (date, source), group in frame.groupby(["date", "source"]):
                terms[(date, source)] = group.drop(columns=["date", "source"]).to_dict("records")
    if QUOTES.exists() and rows:
        frame = pd.read_csv(QUOTES, dtype={"date": str, "phrase": str})
        for (date, source), group in frame.groupby(["date", "source"], sort=False):
            terms[(date, source, "phrases")] = group[["sign", "phrase"]].to_dict("records")
    return rows, terms


def counted(found: list[tuple[str, str, int]]) -> list[dict]:
    tally: dict[tuple, int] = {}
    for word, topic, sign in found:
        tally[(word, topic, sign)] = tally.get((word, topic, sign), 0) + 1
    return [{"word": w, "topic": t, "theme": theme(w, t), "sign": s, "count": c} for (w, t, s), c in sorted(tally.items())]


def quoted(paragraphs: list[str]) -> list[dict]:
    return [{"sign": sign, "phrase": phrase} for phrase, sign in phrases(paragraphs)]


def is_pdf(content: bytes) -> bool:
    return content[:5] == b"%PDF-"


class Blocked(Exception):
    """The site answered with its bot check: stop asking for the rest of the run."""


def get(url: str, store: VintageStore, session: requests.Session, pause: float, timeout: int = 90):
    """Fetch and archive one address, then wait ``pause`` seconds. Raises Blocked on the bot check's answer."""
    got = fetch(url, store, session, timeout=timeout)
    time.sleep(pause)
    if got.status in (403, 429) or CHALLENGE in got.content[:4000]:
        raise Blocked(f"HTTP {got.status}, the site's bot check")
    return got


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=900, help="stop reading new documents after this many seconds")
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between requests to the Banco Central's site")
    parser.add_argument("--refresh", action="store_true", help="read every year and document again")
    parser.add_argument("--docs", action="store_true", help="print the meetings each year lists")
    parser.add_argument("--rescore", metavar="ARCHIVE", help="score every meeting again from an archive, no requests")
    args = parser.parse_args()
    if args.rescore:
        return rescore(Path(args.rescore))
    started = time.monotonic()
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    state = load_state()
    rows, terms = load_rows()
    if args.refresh or state.get("format") != FORMAT:
        print(f"Reader format {state.get('format')} -> {FORMAT}: every year and document is read again."
              if not args.refresh else "Reading every year and document again.")
        state = {"format": FORMAT, "years": {}, "statements": {}, "minutes": {}}
        rows, terms = {}, {}
    today = pd.Timestamp(datetime.now(UTC).date())

    # 1. The meetings, year by year.
    meetings: dict[str, Meeting] = {
        d: Meeting(pd.Timestamp(d), v.get("statement", ""), v.get("minutes", ""))
        for d, v in state.get("meetings", {}).items()}
    errors = 0
    blocked = False
    for year in range(DOCS_START, today.year + 1):
        if str(year) in state["years"] and year < today.year - 1:
            continue
        if blocked:
            break
        found, start = [], 0
        while True:
            try:
                answer = get(docs_year_url(year, start, start + 12), store, session, args.pause, timeout=60)
            except Blocked as exc:
                print(f"{year}: {exc}. Stopping requests for this run.")
                blocked = True
                break
            except requests.RequestException as exc:
                print(f"{year}: {type(exc).__name__}")
                errors += 1
                break
            if answer.status != 200:
                print(f"{year}: HTTP {answer.status}")
                errors += 1
                break
            try:
                page, more = parse_docs(_decode(answer.content))
            except ValueError as exc:
                print(f"{year}: not the expected JSON ({exc})")
                errors += 1
                break
            found += page
            if not more or not page or start >= 48:
                break
            start += 12
        if not found:
            continue
        for m in found:
            meetings[m.date.strftime("%Y-%m-%d")] = m
        state["years"][str(year)] = {"read": today.strftime("%Y-%m-%d"), "meetings": len(found)}
        if args.docs:
            for m in sorted(found, key=lambda m: m.date):
                print(f"  {m.date:%Y-%m-%d} statement {'yes' if m.statement else 'no '} minutes "
                      f"{'yes' if m.minutes else 'no '} {m.statement[:110]}")
    state["meetings"] = {d: {"statement": m.statement, "minutes": m.minutes} for d, m in sorted(meetings.items())}
    print(f"Meetings listed: {len(meetings)}, {min(meetings) if meetings else '-'} to {max(meetings) if meetings else '-'}.")

    # 2. Statements and minutes.
    read = 0
    out_of_time = False
    for key in sorted(meetings, reverse=True):  # newest first: a run cut short keeps the latest meetings
        m = meetings[key]
        if blocked:
            break
        if time.monotonic() - started > args.seconds:
            out_of_time = True
            break
        done = state["statements"].get(key, {})
        try:
            failed_before = done.get("failed") and done.get("link") == m.statement and done.get("reader") == READER
            if (key not in rows and not failed_before) or (key in rows and m.statement and done.get("link") != m.statement):
                statement, content, link = read_statement(m, store, session, args.pause)
                if statement is not None:
                    keep_statement(key, statement, content, link, rows, terms, state)
                    read += 1
                elif key not in rows:
                    print(f"{key}: no statement read ({link or 'no link'})")
                    state["statements"][key] = {"link": m.statement, "failed": today.strftime("%Y-%m-%d"),
                                                "reader": READER}
            if key not in rows or not m.minutes or state["minutes"].get(key, {}).get("link") == m.minutes:
                continue
            pdf = get(m.minutes, store, session, args.pause, timeout=120)
        except Blocked as exc:
            print(f"{key}: {exc}. Stopping requests for this run.")
            blocked = True
            break
        except requests.RequestException as exc:
            print(f"{key}: {type(exc).__name__}")
            continue
        read += keep_minutes(key, m, pdf, rows, terms, state)
    if not rows:
        print("Nothing could be read; files left as they were.")
        return 1
    write(rows, terms, state)
    if out_of_time:
        print(f"Stopped after {args.seconds:.0f} seconds: the remaining documents are read on the next runs.")
    if blocked:
        print("The site's bot check stopped this run: the remaining years and documents are read on the next runs.")
    print(f"Read {read} documents this run. {len(rows)} meetings with a statement, "
          f"{sum(1 for r in rows.values() if r.get('minutes_tone') is not None)} with minutes, "
          f"{min(rows)} to {max(rows)}.")
    summary(rows)
    return 0


def archived(root: Path) -> dict[str, Path]:
    """Each address in a vintage archive's web folder and its latest raw file."""
    out: dict[str, Path] = {}
    for meta in root.glob("web/*/*.meta.json"):
        url = json.loads(meta.read_text(encoding="utf-8")).get("meta", {}).get("url")
        raw = meta.with_name(meta.name.replace(".meta.json", ".raw.gz"))
        if url and raw.exists() and (url not in out or raw.name > out[url].name):
            out[url] = raw
    return out


def rescore(root: Path) -> int:
    """Score every meeting the state lists again from the archived documents: the statement and minutes the last pull
    read, no request to the Banco Central. Writes the files with this FORMAT."""
    import gzip

    state = load_state()
    rows, _ = load_rows()
    files = archived(root)
    new_rows: dict = {}
    terms: dict = {}
    missing = []
    for key in sorted(state.get("meetings", {})):
        link = state.get("statements", {}).get(key, {}).get("link")
        if key not in rows or not link:
            continue
        if link not in files:
            missing.append(f"{key} statement")
            continue
        content = gzip.decompress(files[link].read_bytes())
        when = pd.Timestamp(key)
        statement = (parse_statement_text(pdf_text(content), link, when) if is_pdf(content)
                     else parse_statement(_decode(content), link))
        if statement is None:
            missing.append(f"{key} statement unreadable")
            continue
        statement.date = when
        keep_statement(key, statement, content, link, new_rows, terms, state)
        new_rows[key].update({k: None for k in ("minutes_hawkish", "minutes_dovish", "minutes_tone", "minutes_url",
                                                 "options")})
        minutes = state.get("minutes", {}).get(key, {})
        if minutes.get("link") and not minutes.get("unusable"):
            if minutes["link"] not in files:
                missing.append(f"{key} minutes")
                continue
            pdf = Fetched(minutes["link"], 200, "application/pdf", gzip.decompress(files[minutes["link"]].read_bytes()))
            keep_minutes(key, Meeting(when, link, minutes["link"]), pdf, new_rows, terms, state)
    if not new_rows:
        print("Nothing could be scored; files left as they were.")
        return 1
    if missing:
        print(f"Not in the archive, kept out: {', '.join(missing)}")
    state["format"] = FORMAT
    write(new_rows, terms, state)
    print(f"Scored {len(new_rows)} meetings again from {root}.")
    summary(new_rows)
    return 0


def keep_minutes(key: str, m: Meeting, pdf, rows: dict, terms: dict, state: dict) -> int:
    """Score a meeting's minutes and keep them beside its statement. Returns 1 when they were read."""
    if pdf.status != 200 or not is_pdf(pdf.content):
        print(f"{key} minutes: HTTP {pdf.status}, not a PDF")
        return 0
    text = pdf_text(pdf.content)
    body = minutes_sentences(text)
    digest = hashlib.sha256(pdf.content).hexdigest()
    if not body:
        print(f"{key} minutes: no discussion found")
        state["minutes"][key] = {"link": m.minutes, "sha256": digest, "unusable": True}
        return 0
    found = matches(body)
    hawkish, dovish, score = tone(body)
    row = rows[key]
    dissent = row.get("dissent_bp")
    options = minutes_options(text, int(row["change_bp"]), None if dissent is None or pd.isna(dissent) else int(dissent))
    rows[key].update({"minutes_hawkish": hawkish, "minutes_dovish": dovish, "minutes_tone": round(score, 4),
                      "minutes_url": m.minutes, "options": " ".join(f"{o:+d}" if o else "0" for o in options)})
    terms[(key, "minutes")] = counted(found)
    terms[(key, "minutes", "phrases")] = quoted(body)
    state["minutes"][key] = {"link": m.minutes, "sha256": digest, "sentences": len(body)}
    print(f"{key} minutes: tone {score:+.2f} ({hawkish} hawkish, {dovish} dovish words, {len(body)} sentences), "
          f"options {rows[key]['options']}")
    return 1


def read_statement(m: Meeting, store: VintageStore, session: requests.Session, pause: float):
    """The meeting's statement from its link (a PDF or a page), else from the comunicado-rpm page of its month. Lets
    Blocked through."""
    links = [m.statement] if m.statement else []
    if m.date >= PAGES_START:
        links.append(statement_url(m.date.year, m.date.month))
    for link in links:
        try:
            got = get(link, store, session, pause)
        except requests.RequestException as exc:
            print(f"{m.date:%Y-%m-%d}: {type(exc).__name__}")
            continue
        if got.status != 200:
            continue
        if is_pdf(got.content):
            statement = parse_statement_text(pdf_text(got.content), link, m.date)
        else:
            statement = parse_statement(_decode(got.content), link)
            if statement is not None and abs((statement.date - m.date).days) > 3:
                statement = None  # another meeting of the same month
        if statement is not None:
            statement.date = m.date
            return statement, got.content, link
    return None, b"", links[0] if links else ""


def keep_statement(key: str, statement, content: bytes, link: str, rows: dict, terms: dict, state: dict) -> None:
    found = matches(statement.paragraphs)
    hawkish, dovish, score = tone(statement.paragraphs)
    themes = by_theme(found)
    old = rows.get(key, {})
    rows[key] = {"date": key, "action": statement.action, "change_bp": statement.change_bp, "level": statement.level,
                 "unanimous": {True: "yes", False: "no", None: ""}[statement.unanimous],
                 "dissent_bp": statement.dissent_bp, "hawkish": hawkish, "dovish": dovish, "tone": round(score, 4),
                 **{f"tone_{t}": round(v, 4) for t, v in themes.items()}, "url": link,
                 **{k: old.get(k) for k in ("minutes_hawkish", "minutes_dovish", "minutes_tone", "minutes_url", "options")}}
    terms[(key, "statement")] = counted(found)
    terms[(key, "statement", "phrases")] = quoted(statement.paragraphs)
    state["statements"][key] = {"link": link, "sha256": hashlib.sha256(content).hexdigest()}
    print(f"{key}: {statement.action} {statement.change_bp:+d} bp to {statement.level}%, unanimous "
          f"{statement.unanimous}, tone {score:+.2f} ({hawkish} hawkish, {dovish} dovish words)")


def write(rows: dict, terms: dict, state: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame([rows[k] for k in sorted(rows)], columns=COLUMNS)
    for col in ("change_bp", "hawkish", "dovish"):
        table[col] = table[col].astype(int)
    for col in ("dissent_bp", "minutes_hawkish", "minutes_dovish"):
        table[col] = pd.to_numeric(table[col]).astype("Int64")
    table.to_csv(OUT, index=False)
    counts = sorted(k for k in terms if len(k) == 2)
    flat = [{"date": d, "source": src, **t} for (d, src) in counts if d in rows for t in terms[(d, src)]]
    pd.DataFrame(flat, columns=TERM_COLUMNS).to_csv(TERMS, index=False)
    said = sorted(k for k in terms if len(k) == 3)
    lines = [{"date": d, "source": src, **q} for (d, src, _) in said if d in rows for q in terms[(d, src, "phrases")]]
    pd.DataFrame(lines, columns=QUOTE_COLUMNS).to_csv(QUOTES, index=False)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(table)} meetings), {TERMS.relative_to(ROOT)} ({len(flat)} rows) and "
          f"{QUOTES.relative_to(ROOT)} ({len(lines)} phrases).")


def summary(rows: dict) -> None:
    """How each tone lines up with the decisions: correlation with the change at the same meeting and the next, and
    how often its sign matched the next move, against repeating the last move."""
    if len(rows) < 8:
        return
    table = pd.DataFrame([rows[k] for k in sorted(rows)])
    table["next_bp"] = table["change_bp"].shift(-1)
    moved = table.dropna(subset=["next_bp"])
    moved = moved[moved["next_bp"] != 0]
    last_move = table["change_bp"].astype(float).replace(0.0, float("nan")).ffill()
    naive = ((last_move.loc[moved.index] > 0) == (moved["next_bp"] > 0)).mean()
    for col, name in (("tone", "statements"), ("minutes_tone", "minutes")):
        t = pd.to_numeric(table[col], errors="coerce")
        ok = moved[pd.to_numeric(moved[col], errors="coerce").notna()]
        match = ((pd.to_numeric(ok[col]) > 0) == (ok["next_bp"] > 0)).mean() if len(ok) else float("nan")
        print(f"Tone of the {name}: correlation {t.corr(table['change_bp']):+.2f} with the same meeting's change, "
              f"{t.corr(table['next_bp']):+.2f} with the next meeting's. At the {len(ok)} next meetings that moved the "
              f"rate, its sign matched the move {match:.0%} of the time.")
    print(f"Repeating the direction of the last move matched {naive:.0%} of those moves.")


if __name__ == "__main__":
    raise SystemExit(main())
