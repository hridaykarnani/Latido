"""Release calendar: the Banco Central's statistical calendar and INE's agenda.

BCCh: https://www.bcentral.cl/web/banco-central/calendario-estadistico lists a year by
month, day and release, with no times. The page loads each year as JSON from a Liferay
resource URL (POST {"anio": year, "tipoEventoId": 0}); the categories are the page's tabs.
If the JSON call fails, the year shown in the page's HTML is parsed instead. The Banco
Central publishes these statistics at 8:30 Santiago time: its weekly agenda ("Agenda
Semanal", on the press page) lists them under "8:30 horas: Publicación en el sitio web"
(the Imacec, national and regional accounts, the balance of payments, the EEE, the EOF,
the weekly indicators, the Boletín Estadístico...), so `with_bcch_times` gives its rows
without a time `BCCH_TIME`.

BCCh policy calendar: the statistical calendar leaves out the monetary and financial
policy meetings and reports, which the Banco Central announces a year ahead on
https://www.bcentral.cl/es/web/banco-central/noticias-y-publicaciones/prensa/calendario-de-politica-monetaria-y-financiera.
They are kept by hand in `registry/policy_calendar.csv` (`policy_events`), with the
times its press notes give: the RPM's and RPF's statements from 18:00 on the meeting's
last day, the IPoM and the IEF at 9:00. Add each new year's dates when the Banco Central
publishes them (usually in the third quarter).

INE: https://www.ine.gob.cl/inicio/agendaestadistica/ shows the rest of the current month
with day, time and release. Month headers carry no year, so the year is inferred from the
fetch date. The page links the full year as a PDF grid (product rows; a "Día" line with the
day in each month and a "Período" line with the reference period): monthly products, with
a day in each of the twelve months, are read from it. The agenda page wins for the months
it shows.

Every page and response is archived raw (VintageStore.save_bytes) before it is parsed.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import requests

from chilelatido.vintage import VintageStore
from chilelatido.web import USER_AGENT, archive_key

BCCH_PAGE = "https://www.bcentral.cl/web/banco-central/calendario-estadistico"
BCCH_RESOURCE = (
    "https://www.bcentral.cl/calendario-estadistico?p_p_id=bcentral_evento_estadistico_web_"
    "BcentralEventoEstadisticoWebPortlet&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view"
    "&p_p_resource_id=%2FgetEventosPorAnioTipo&p_p_cacheability=cacheLevelPage"
)
INE_PAGE = "https://www.ine.gob.cl/inicio/agendaestadistica/"
INE_YEAR_PDF = "https://www.ine.gob.cl/docs/default-source/prensa-y-comunicacion/calendario/calendario-de-publicaciones.pdf"
BCCH_TIME = "08:30"  # the statistical releases' time in the Banco Central's weekly agenda
POLICY_CALENDAR = Path(__file__).resolve().parents[1] / "registry" / "policy_calendar.csv"
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre"]
COLUMNS = ["date", "time", "source", "category", "release", "url"]


@dataclass
class Event:
    date: str  # YYYY-MM-DD
    time: str  # HH:MM in Santiago, or "" when the source gives none
    source: str  # "BCCh" or "INE"
    category: str
    release: str
    url: str = ""


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c)).lower().strip()


def month_number(name: str) -> int:
    return MONTHS.index(_fold(name)) + 1


def _soup(html: str):
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "html.parser")


# ---------------------------------------------------------------- BCCh


def parse_bcch_page(html: str) -> tuple[str, dict[int, str], int | None, list[Event]]:
    """Resource URL, category names by id, the year shown, and that year's events."""
    soup = _soup(html)
    match = re.search(r"var resourceURL\s*=\s*'([^']+)'", html)
    resource = match.group(1) if match else BCCH_RESOURCE
    categories = {}
    for tab in soup.select("[data-tipo-evento-id]"):
        if "nav-link" in (tab.get("class") or []):
            categories[int(tab["data-tipo-evento-id"])] = tab.get_text(" ", strip=True)
    year = None
    select = soup.find("select", id=re.compile("selectorAnio"))
    if select is not None:
        chosen = select.find("option", selected=True)
        if chosen is not None and chosen.get("value", "").isdigit():
            year = int(chosen["value"])
    events = []
    if year is not None:
        for month_block in soup.select("[data-mes]"):
            month = int(month_block["data-mes"])
            for item in month_block.select("li[data-tipo-evento-id]"):
                day_text = item.select_one(".calen-estd-month-number")
                if day_text is None or not day_text.get_text(strip=True).isdigit():
                    continue
                day = int(day_text.get_text(strip=True))
                category = categories.get(int(item["data-tipo-evento-id"]), "")
                for link in item.select(".calen-estd-month-text a"):
                    events.append(Event(date(year, month, day).isoformat(), "", "BCCh", category,
                                        link.get_text(" ", strip=True), link.get("href", "")))
    return resource, categories, year, events


def _first(mapping: dict, *names: str, default=""):
    for name in names:
        if mapping.get(name) not in (None, ""):
            return mapping[name]
    return default


def parse_bcch_json(data: dict, year: int, categories: dict[int, str]) -> list[Event]:
    """Events from the calendar's JSON: meses[] -> grupos[] (dia, events) -> name and link."""
    events = []
    for month in data.get("meses", []):
        number = int(month.get("mes"))
        for group in month.get("grupos", []):
            day = int(group.get("dia"))
            group_type = _first(group, "tipoEventoId", "idTipoEvento", "tipoEvento", default=None)
            items = _first(group, "eventos", "items", "publicaciones", default=[])
            for item in items:
                kind = _first(item, "tipoEventoId", "idTipoEvento", default=group_type)
                try:
                    category = categories.get(int(kind), "") if kind not in (None, "") else ""
                except (TypeError, ValueError):
                    category = str(kind)
                name = _first(item, "titulo", "nombre", "title", "descripcion", "texto")
                url = _first(item, "url", "link", "href", "enlace", "urlEvento")
                if name:
                    events.append(Event(date(year, number, day).isoformat(), "", "BCCh", category, str(name), str(url)))
    return events


def fetch_bcch(years: list[int], store: VintageStore, session: requests.Session) -> tuple[list[Event], list[str]]:
    """Events for each year, and notes on anything that fell back or failed."""
    notes = []
    page = session.get(BCCH_PAGE, timeout=90, headers={"User-Agent": USER_AGENT})
    store.save_bytes("web", archive_key(BCCH_PAGE), page.content, meta={"url": BCCH_PAGE, "status": page.status_code})
    resource, categories, shown, html_events = parse_bcch_page(page.text)
    events = []
    for year in years:
        body = json.dumps({"anio": year, "tipoEventoId": 0}).encode()
        try:
            response = session.post(resource, data=body, timeout=90, headers={
                "User-Agent": USER_AGENT, "Content-Type": "application/json; charset=UTF-8", "Referer": BCCH_PAGE})
            store.save_bytes("web", f"bcch_calendar_{year}", response.content,
                             meta={"url": resource, "status": response.status_code, "request": {"anio": year, "tipoEventoId": 0}})
            payload = response.json()
            year_events = parse_bcch_json(payload, year, categories)
            if not year_events:
                raise ValueError("no events in the JSON (the year may not be published yet)")
            if not any(e.url for e in year_events):
                group = next((g for m in payload.get("meses", []) for g in m.get("grupos", [])), {})
                items = _first(group, "eventos", "items", "publicaciones", default=[])
                notes.append(f"BCCh {year}: no links found; group keys {sorted(group)}, "
                             f"event keys {sorted(items[0]) if items and isinstance(items[0], dict) else []}")
            events += year_events
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            if year == shown and html_events:
                events += html_events
                notes.append(f"BCCh {year}: JSON failed ({type(exc).__name__}), used the page's HTML")
            else:
                notes.append(f"BCCh {year}: no events ({type(exc).__name__}: {str(exc)[:120]})")
    return events, notes


# ---------------------------------------------------------------- INE


def parse_ine_agenda(html: str, today: date) -> list[Event]:
    """Month blocks with day, time and title; the year follows the fetch date."""
    events = []
    year, previous = today.year, None
    for block in _soup(html).select("div.cuadroMes"):
        title = block.select_one(".tituloMesEaV2")
        if title is None:
            continue
        try:
            month = month_number(title.get_text(strip=True))
        except ValueError:
            continue
        if previous is None and month < today.month - 6:
            year += 1  # a January page fetched in late December
        elif previous is not None and month < previous:
            year += 1
        previous = month
        for item in block.select("div.eventoAgendaV2"):
            day = re.search(r"\d{1,2}", item.select_one(".diaea2").get_text() if item.select_one(".diaea2") else "")
            if not day:
                continue
            hour = re.search(r"\d{1,2}:\d{2}", item.select_one(".horaea2").get_text() if item.select_one(".horaea2") else "")
            name = item.select_one(".tituloea2")
            events.append(Event(date(year, month, int(day.group())).isoformat(), hour.group() if hour else "", "INE",
                                "", name.get_text(" ", strip=True) if name else "", ""))
    return events


def fetch_ine(store: VintageStore, session: requests.Session, today: date) -> list[Event]:
    page = session.get(INE_PAGE, timeout=90, headers={"User-Agent": USER_AGENT})
    store.save_bytes("web", archive_key(INE_PAGE), page.content, meta={"url": INE_PAGE, "status": page.status_code})
    return parse_ine_agenda(page.text, today)


# INE's yearly PDF: abbreviations in the "Período" line, and rolling quarters for the ENE.
MONTH_ABBREVIATIONS = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8,
                       "sep": 9, "sept": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}
ROLLING_QUARTERS = {"DEF": 12, "EFM": 1, "FMA": 2, "MAM": 3, "AMJ": 4, "MJJ": 5, "JJA": 6, "JAS": 7,
                    "ASO": 8, "SON": 9, "OND": 10, "NDE": 11}
SMALL_WORDS = {"de", "del", "la", "las", "el", "los", "al", "y", "e", "en", "por", "a", "o", "u", "para", "con"}
DAY_LINE = re.compile(r"D[ií]a\b")
PERIOD_LINE = re.compile(r"Per[ií]odo")  # the PDF can run it into the last day: "31Período"
TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
PERIOD_LABEL = re.compile(r"\b([a-z]{3,4})-(\d{2})\b|\b([A-Z]{3})\s+(\d{2})\b")


def spanish_title(text: str) -> str:
    """'ÍNDICE DE PRECIOS AL CONSUMIDOR (IPC)' -> 'Índice de Precios al Consumidor (IPC)'."""
    words = []
    for i, word in enumerate(text.split()):
        if word.startswith("("):
            words.append(word)  # acronyms, in parentheses, stay as they are
            continue
        low = word.lower()
        words.append(low if i and low in SMALL_WORDS else low[:1].upper() + low[1:])
    return " ".join(words)


def period_text(label: str) -> tuple[str, int, int] | None:
    """'nov-25' -> ('noviembre 2025', 2025, 11); 'SON 26' -> ('septiembre – noviembre 2026', 2026, 11).

    Rolling quarters carry the year of their middle month; the returned month is the last.
    """
    match = PERIOD_LABEL.fullmatch(label.strip())
    if match is None:
        return None
    if match.group(1):
        month = MONTH_ABBREVIATIONS.get(match.group(1))
        if month is None:
            return None
        year = 2000 + int(match.group(2))
        return f"{MONTHS[month - 1]} {year}", year, month
    first = ROLLING_QUARTERS.get(match.group(3))
    if first is None:
        return None
    middle_year = 2000 + int(match.group(4))
    middle = first % 12 + 1
    start_year = middle_year - 1 if first > middle else middle_year
    last = (first + 1) % 12 + 1
    end_year = middle_year + 1 if last < middle else middle_year
    if start_year == end_year:
        return f"{MONTHS[first - 1]} – {MONTHS[last - 1]} {end_year}", end_year, last
    return f"{MONTHS[first - 1]} {start_year} – {MONTHS[last - 1]} {end_year}", end_year, last


def _left(line: str, stop: int) -> str:
    """The product-name text on a line: what comes before the time, 'Día' or 'Período'."""
    head = line[:stop]
    time = TIME.search(head)
    if time:
        head = head[: time.start()]
    indent = len(line) - len(line.lstrip())
    return head.strip() if indent < 60 else ""  # far-right notes are not names


def evenly_spaced(positions: list[int]) -> bool:
    """One day per month column: the gaps between days are about equal."""
    gaps = [b - a for a, b in zip(positions, positions[1:])]
    return bool(gaps) and min(gaps) > 0 and max(gaps) <= 1.5 * min(gaps)


def parse_ine_year(text: str) -> list[Event]:
    """Monthly products from the text of INE's yearly calendar (pypdf layout mode)."""
    year_match = re.search(r"CALENDARIO\s+(\d{4})", text)
    if year_match is None:
        return []
    year = int(year_match.group(1))
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if "PRODUCTOS" in line and "HORA" in line), None)
    if start is None:
        return []

    products, pending = [], []
    current: dict | None = None

    def flush():
        nonlocal current
        if current is not None and current.get("days"):
            products.append(current)
        current = None

    for line in lines[start + 1:]:
        if not line.strip():
            if current is not None and current.get("days") and current.get("periods") is None:
                flush()
            continue
        day_at, period_at = DAY_LINE.search(line), PERIOD_LINE.search(line)
        first_key = min([m.start() for m in (day_at, period_at) if m] or [len(line)])
        name = _left(line, first_key)
        time = TIME.search(line[:first_key])
        if day_at:
            if current is not None:
                flush()
            current = {"name": [*pending, name], "time": None, "days": None, "periods": None}
            pending = []
            stop = period_at.start() if period_at and period_at.start() > day_at.end() else len(line)
            found = list(re.finditer(r"\b\d{1,2}\b", line[day_at.end():stop]))
            current["days"] = [int(m.group()) for m in found]
            current["positions"] = [m.start() for m in found]
        elif current is not None and current.get("periods") is None:
            current["name"].append(name)
        else:
            pending.append(name)
        if current is not None and time and not current["time"]:
            current["time"] = f"{int(time.group(1)):02d}:{time.group(2)}"
        if period_at and current is not None:
            labels = [m.group(0) for m in PERIOD_LABEL.finditer(line[period_at.end():])]
            current["periods"] = labels
            flush()
    flush()

    events = []
    for product in products:
        days, periods = product["days"], product["periods"] or []
        if len(days) != 12 or periods and len(periods) != 12 or not evenly_spaced(product["positions"]):
            continue  # quarterly or irregular rows: the grid does not say which month
        name = spanish_title(" ".join(part for part in product["name"] if part))
        for month, day in enumerate(days, start=1):
            try:
                when = date(year, month, day)
            except ValueError:
                continue
            release = name
            if periods:
                parsed = period_text(periods[month - 1])
                if parsed:
                    release = f"{name}, período {parsed[0]}"
            events.append(Event(when.isoformat(), product["time"] or "", "INE", "", release, ""))
    return events


def fetch_ine_year(store: VintageStore, session: requests.Session) -> list[Event]:
    from chilelatido.web import pdf_text

    response = session.get(INE_YEAR_PDF, timeout=90, headers={"User-Agent": USER_AGENT})
    store.save_bytes("web", archive_key(INE_YEAR_PDF), response.content,
                     meta={"url": INE_YEAR_PDF, "status": response.status_code})
    response.raise_for_status()
    return parse_ine_year("\n".join(pdf_text(response.content)))


# ---------------------------------------------------------------- merge


def merge(existing: pd.DataFrame, events: list[Event], *, bcch_years: list[int], ine_months: list[str],
          ine_years: list[int] | None = None) -> pd.DataFrame:
    """Replace BCCh rows for the years fetched and INE rows for the years or months read; keep the rest.

    INE's agenda page shows the rest of the current month, so for those months only rows on or
    after its first date are replaced; earlier releases that month stay.
    """
    new = pd.DataFrame([asdict(e) for e in events], columns=COLUMNS)
    if existing.empty:
        keep = existing
    else:
        years = existing["date"].str[:4].astype(int)
        months = existing["date"].str[:7]
        ine = existing["source"] == "INE"
        new_ine = new[new["source"] == "INE"]
        first = new_ine.groupby(new_ine["date"].str[:7])["date"].min().to_dict()
        from_first = existing["date"] >= months.map(lambda m: first.get(m, m + "-01"))
        replaced = ((existing["source"] == "BCCh") & years.isin(bcch_years)) | (
            ine & months.isin(ine_months) & from_first) | (ine & years.isin(ine_years or []))
        keep = existing[~replaced]
    out = pd.concat([keep, new], ignore_index=True).fillna("")
    out = out.drop_duplicates(subset=["date", "source", "release"], keep="last")
    return out.sort_values(["date", "time", "source", "release"]).reset_index(drop=True)[COLUMNS]


def with_bcch_times(calendar: pd.DataFrame) -> pd.DataFrame:
    """The Banco Central's rows without a time get `BCCH_TIME` (its statistics come out at 8:30). Rows with a time, and
    INE's, are left as they are."""
    out = calendar.copy()
    if out.empty:
        return out
    blank = (out["source"] == "BCCh") & (out["time"].fillna("").str.strip() == "")
    out.loc[blank, "time"] = BCCH_TIME
    return out


def policy_events(path: str | Path = POLICY_CALENDAR) -> list[Event]:
    """The Banco Central's policy meetings and reports from `registry/policy_calendar.csv` (date, time, source,
    category, release, url), a file kept by hand from its policy calendar. A row without a date, a time or a name is
    refused, since every event there has all three."""
    table = read_calendar(path)
    events = []
    for row in table.itertuples(index=False):
        if not (row.date and row.time and row.release):
            raise ValueError(f"policy calendar: incomplete row {tuple(row)}")
        date.fromisoformat(row.date)
        events.append(Event(row.date, row.time, row.source or "BCCh", row.category, row.release, row.url))
    return events


def read_calendar(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, dtype=str).fillna("")
