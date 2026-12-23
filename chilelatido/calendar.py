"""Release calendar: the Banco Central's statistical calendar and INE's agenda.

BCCh: https://www.bcentral.cl/web/banco-central/calendario-estadistico lists a year by
month, day and release, with no times. The page loads each year as JSON from a Liferay
resource URL (POST {"anio": year, "tipoEventoId": 0}); the categories are the page's tabs.
If the JSON call fails, the year shown in the page's HTML is parsed instead.

INE: https://www.ine.gob.cl/inicio/agendaestadistica/ shows the rest of the current month
with day, time and release (the full year is a PDF). Month headers carry no year, so the
year is inferred from the fetch date.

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


# ---------------------------------------------------------------- merge


def merge(existing: pd.DataFrame, events: list[Event], *, bcch_years: list[int], ine_months: list[str]) -> pd.DataFrame:
    """Replace BCCh rows for the years fetched and INE rows for the months shown; keep the rest."""
    new = pd.DataFrame([asdict(e) for e in events], columns=COLUMNS)
    if existing.empty:
        keep = existing
    else:
        years = existing["date"].str[:4].astype(int)
        months = existing["date"].str[:7]
        replaced = ((existing["source"] == "BCCh") & years.isin(bcch_years)) | (
            (existing["source"] == "INE") & months.isin(ine_months))
        keep = existing[~replaced]
    out = pd.concat([keep, new], ignore_index=True).fillna("")
    out = out.drop_duplicates(subset=["date", "source", "release"], keep="last")
    return out.sort_values(["date", "time", "source", "release"]).reset_index(drop=True)[COLUMNS]


def read_calendar(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, dtype=str).fillna("")
