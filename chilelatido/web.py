"""Fetch public pages and files from the project's official sources, archive them, summarize them.

Only the hosts in OFFICIAL_HOSTS are fetched (CLAUDE.md, "Hosts this project reads").
Every response is saved raw to the vintage store (source "web") before anything reads it.
The summaries help write parsers from a session that cannot reach these hosts itself:
the bde workflow's inspect task prints them as annotations.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests

from chilelatido.vintage import VintageStore

OFFICIAL_HOSTS = {
    "si3.bcentral.cl",
    "www.bcentral.cl",
    "www.ine.gob.cl",
    "stat.ine.cl",
    "www.spensiones.cl",
    "www.dipres.gob.cl",
    "www.cmfchile.cl",
    "www.coordinador.cl",
    "estadisticas.bcrp.gob.pe",  # Peru's central bank, which republishes JP Morgan's EMBIG spreads (Chile's included)
    "cibe.bolsadesantiago.com",  # the Santiago exchange (nuam): its daily bulletin carries the IPSA's official close
    "www.bolsadesantiago.com",
    "cdn.cboe.com",  # Cboe, which calculates the VIX: its daily history
    "fred.stlouisfed.org",  # the St. Louis Fed's FRED: the S&P 500 (licensed), Treasury yields and the dollar index
    "api.exchange.coinbase.com",  # Coinbase Exchange's public market data: bitcoin's daily candles
    "www.imf.org",  # the IMF's DataMapper API: the World Economic Outlook by country
    "dt.gob.cl",  # the Dirección del Trabajo: monthly reports on contract terminations (dismissal letters)
    "www.cne.cl",  # the Comisión Nacional de Energía: retail fuel prices by region
    "www.dt.gob.cl",
    "www.cochilco.cl",  # the Comisión Chilena del Cobre: La Rueda, its daily bulletin of LME copper prices
    "home.treasury.gov",  # the US Treasury: the daily par yield curve (the CMT yields H.15 and FRED republish)
    "www.federalreserve.gov",  # the Federal Reserve Board: the excess bond premium (public domain), for the FCI
    "www.financialresearch.gov",  # the US Treasury's Office of Financial Research: its financial stress index, for the FCI
}
USER_AGENT = "Latido/0.1 (+https://github.com/hridaykarnani/Latido)"
SOURCE = "web"
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in OFFICIAL_HOSTS:
        raise ValueError(f"not an official https source for this project: {url}")
    return url


def archive_key(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path.strip("/") + (("?" + parts.query) if parts.query else "")
    return _SAFE.sub("_", f"{parts.hostname}/{path}").strip("_")[:180] or parts.hostname


@dataclass
class Fetched:
    url: str
    status: int
    content_type: str
    content: bytes
    last_modified: str = ""  # the server's Last-Modified header, when it sends one (when a file was posted)


def fetch(
    url: str,
    store: VintageStore,
    session: requests.Session | None = None,
    timeout: int = 90,
    form: dict | None = None,
) -> Fetched:
    """GET an official URL (or POST ``form`` to it) and archive the raw bytes before returning them."""
    check_url(url)
    session = session or requests.Session()
    if form is None:
        response = session.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    else:
        response = session.post(url, data=form, timeout=timeout, headers={"User-Agent": USER_AGENT})
    fetched = Fetched(
        url,
        response.status_code,
        response.headers.get("Content-Type", ""),
        response.content,
        response.headers.get("Last-Modified", "") or "",
    )
    store.save_bytes(
        SOURCE,
        archive_key(url),
        fetched.content,
        meta={"url": url, "final_url": response.url, "status": fetched.status, "content_type": fetched.content_type,
              "last_modified": fetched.last_modified, "form": form or {}},
    )
    return fetched


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def summarize_html(text: str, max_chars: int, find: list[str]) -> list[str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    out = [f"title: {soup.title.get_text(strip=True) if soup.title else ''}"]
    for select in soup.find_all("select")[:6]:
        options = [f"{o.get('value', '')}={o.get_text(strip=True)}" for o in select.find_all("option")[:15]]
        out.append(f"select name={select.get('name')} id={select.get('id')}: {', '.join(options)}")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"\.(zip|xlsx?|csv|pdf|ics)(\?|$)|year=|anio=|ano=|p_p_id", href, re.I):
            links.append(f"{a.get_text(' ', strip=True)[:60]} -> {href[:200]}")
    if links:
        out.append("links:")
        out += [f"  {link}" for link in links[:40]]
    for needle in find:
        node = soup.find(string=re.compile(rf"^\s*{re.escape(needle)}\s*$", re.I))
        if node is None:
            node = soup.find(string=re.compile(re.escape(needle), re.I))
        if node is None:
            out.append(f"find {needle!r}: not found")
            continue
        element = node.parent
        trail = []
        for ancestor in [element, *list(element.parents)[:5]]:
            if getattr(ancestor, "name", None) in (None, "[document]"):
                break
            classes = ".".join(ancestor.get("class", []))
            trail.append(f"{ancestor.name}{'.' + classes if classes else ''}")
        container = element.parent.parent if element.parent is not None and element.parent.parent is not None else element
        snippet = re.sub(r"\s+", " ", str(container))[:2500]
        out.append(f"find {needle!r}: path {' < '.join(trail)}")
        out.append(f"  html: {snippet}")
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in soup.get_text("\n").splitlines()]
    visible = "\n".join(line for line in lines if line)
    out.append(f"text ({len(visible)} chars, first {max_chars}):")
    out.append(visible[:max_chars])
    return out


def _delimiter(line: str) -> str:
    return max([";", ",", "\t", "\\", "|"], key=line.count)


def summarize_zip(data: bytes) -> list[str]:
    """Members, with small text files in full and every column of large ones."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist()[:30]:
            out.append(f"member {info.filename} ({info.file_size:,} bytes)")
            if not info.filename.lower().endswith((".csv", ".txt")):
                continue
            with archive.open(info) as handle:
                if info.file_size <= 64_000:
                    lines = _decode(handle.read()).splitlines()[:300]
                    out += [f"  | {line[:300]}" for line in lines]
                    continue
                head = _decode(handle.read(200_000)).splitlines()
            columns = head[0].split(_delimiter(head[0]))
            out.append(f"  columns ({len(columns)}, separated by {_delimiter(head[0])!r}): {', '.join(columns)}")
            for line in head[1:4]:
                out.append(f"  | {line[:1500]}")
    return out


def grep_raw(text: str, patterns: list[str], context: int = 220, limit: int = 8) -> list[str]:
    """Matches of each regex in the raw document (scripts included), with context."""
    out = []
    for pattern in patterns:
        hits = list(re.finditer(pattern, text, re.I))
        out.append(f"grep {pattern!r}: {len(hits)} match(es)")
        for hit in hits[:limit]:
            start, end = max(0, hit.start() - context), min(len(text), hit.end() + context)
            out.append("  ~ " + re.sub(r"\s+", " ", text[start:end]))
    return out


def pdf_text(data: bytes) -> list[str]:
    """The text of each page of a PDF (pypdf's layout mode keeps table rows on one line)."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:  # noqa: BLE001 - some pages only extract in the default mode
            pages.append(page.extract_text() or "")
    return pages


def pdf_dates(data: bytes) -> str:
    """The PDF's own creation and modification dates (when the file was made), if it records them."""
    from pypdf import PdfReader

    try:
        info = PdfReader(io.BytesIO(data)).metadata or {}
    except Exception:  # noqa: BLE001 - a summary line, never a reason to fail
        return ""
    fields = {"/CreationDate": "created", "/ModDate": "modified", "/Producer": "producer"}
    return ", ".join(f"{label} {info[key]}" for key, label in fields.items() if info.get(key))


def pdf_created(data: bytes) -> str:
    """When the PDF says it was made, as ISO 8601 ("D:20261224101744-03'00'" -> "2026-12-24T10:17:44-03:00"), or ""."""
    from pypdf import PdfReader

    try:
        raw = str((PdfReader(io.BytesIO(data)).metadata or {}).get("/CreationDate") or "")
    except Exception:  # noqa: BLE001 - a record of when, never a reason to fail
        return ""
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(?:([+-])(\d{2})'?(\d{2})'?|Z)?", raw)
    if not m:
        return ""
    y, mo, d, h, mi, se, sign, oh, om = m.groups()
    zone = f"{sign}{oh}:{om}" if sign else "+00:00"
    return f"{y}-{mo}-{d}T{h}:{mi}:{se}{zone}"


def summarize_pdf(data: bytes, max_chars: int, grep: list[str] | None) -> list[str]:
    pages = pdf_text(data)
    text = "\n".join(f"--- page {i + 1}\n{page}" for i, page in enumerate(pages))
    out = [f"pdf: {len(pages)} page(s), {len(text):,} characters of text"]
    dates = pdf_dates(data)
    if dates:
        out.append(f"pdf metadata: {dates}")
    if grep:
        out += grep_raw(text, grep)
    out.append(f"text (first {max_chars}):")
    out.append(text[:max_chars])
    return out


BIFF = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # old binary Excel (.xls)


def is_xlsx(data: bytes) -> bool:
    if data[:2] != b"PK":
        return False
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return "xl/workbook.xml" in archive.namelist()


def summarize_excel(data: bytes, rows: int = 60) -> list[str]:
    """Every sheet's size and its first rows, cell by cell (pandas with xlrd or openpyxl)."""
    import pandas as pd

    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None)
    out = [f"excel: {len(sheets)} sheet(s)"]
    for name, frame in sheets.items():
        out.append(f"-- sheet {name!r}: {frame.shape[0]} rows x {frame.shape[1]} columns")
        for i, row in frame.head(rows).iterrows():
            width = 200 if i < 8 else 40  # headers in full, data cells short
            cells = ["" if pd.isna(v) else str(v)[:width] for v in row.tolist()]
            while cells and cells[-1] == "":
                cells.pop()
            if cells:
                out.append(f"  {i:>3} | " + " | ".join(cells))
        if frame.shape[0] > rows:
            out.append("  ... last rows:")
            for i, row in frame.tail(5).iterrows():
                cells = ["" if pd.isna(v) else str(v)[:40] for v in row.tolist()]
                out.append(f"  {i:>3} | " + " | ".join(cells).rstrip(" |"))
    return out


def summarize(
    fetched: Fetched, max_chars: int = 6000, find: list[str] | None = None, grep: list[str] | None = None
) -> str:
    kind = fetched.content_type.lower()
    posted = f", Last-Modified {fetched.last_modified}" if fetched.last_modified else ""
    out = [
        f"== {fetched.url}",
        f"status {fetched.status}, {fetched.content_type or 'no content type'}, {len(fetched.content):,} bytes{posted}",
    ]
    data = fetched.content
    if data[:5] == b"%PDF-":
        return "\n".join(out + summarize_pdf(data, max_chars, grep))
    if data[:8] == BIFF or is_xlsx(data):
        return "\n".join(out + summarize_excel(data))
    if grep and data[:2] != b"PK":
        out += grep_raw(_decode(data), grep)
    if data[:2] == b"PK":
        out += summarize_zip(data)
    elif "json" in kind or data.lstrip()[:1] in (b"{", b"["):
        try:
            import json

            out.append(json.dumps(json.loads(_decode(data)), ensure_ascii=False, indent=1)[:max_chars])
        except ValueError:
            out.append(_decode(data[:max_chars]))
    elif "html" in kind or data.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        out += summarize_html(_decode(data), max_chars, find or [])
    elif "csv" in kind or "text/plain" in kind:
        out += [f"  | {line[:400]}" for line in _decode(data[:8000]).splitlines()[:10]]
    return "\n".join(out)
