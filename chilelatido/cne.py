"""Retail fuel prices from the Comisión Nacional de Energía (CNE): the workbook "precios_comb_liquidos_en_el_pais",
nominal pesos per liter at the pump, by region, one row a month since 1994.

- Files: one workbook, linked from PAGE (the CNE's hydrocarbon statistics), replaced each month under a new name that
  carries the date of its latest observation (precios_comb_liquidos_en_el_pais-2026-12-07.xlsx).
- Sheets: one per fuel ("Gasolina 93 sp", "Gasolina 95 sp", "Gasolina 97 sp", "Petróleo Diesel", "Kerosene
  Doméstico"), found by name. Each has a header row starting at the cell "Fecha" with the regional capitals
  (METROPOLITANA for the Región Metropolitana, then ARICA ... PUNTA ARENAS), found by name, and a row per month. Until
  December 2012 the figures come from SERNAC's price survey and since January 2013 from the CNE's price information
  system, the average price at the stations of each region on one day of the month (the first Monday or so, recently:
  "2026-12-07 23:59:59"), which dates the row by its month. ND (not available) and NE (does not exist) are missing.
- Checks: prices between 50 and 5,000 pesos per liter. An isolated spike is left out and listed: a price more than
  OUTLIER (30%) away from the median of the other regions the same month (when at least five report) and from the same
  region's own price in the months before and after (October 2026's gasoline 93 in Valparaíso reads 2,402.9 against
  about 1,500 elsewhere and in its own September and November).
- Checked on December 24, 2026 against the Universidad Diego Portales' fuel bulletin, which uses these data: in the
  Región Metropolitana, gasoline 93 at 1,198 pesos per liter in December 2025 and 1,124 in February 2026, gasoline 97
  at 1,270 and 1,194, diesel at 979 and 922, as here.
"""

from __future__ import annotations

import io
import re
from urllib.parse import urljoin

import numpy as np
import pandas as pd

from chilelatido.calendar import _fold

PAGE = "https://www.cne.cl/estadisticas/hidrocarburo/"
WORKBOOK = re.compile(r"precios_comb_liquidos_en_el_pais-(\d{4}-\d{2}-\d{2})\.xlsx", re.IGNORECASE)
# Sheet name (folded, without spaces) -> key. Matched as prefixes, so "gasolina93sp" and "gasolina 93 s/p" both read.
FUELS = {"gasolina93": "gasoline_93", "gasolina95": "gasoline_95", "gasolina97": "gasoline_97",
         "petroleodiesel": "diesel", "kerosene": "kerosene"}
# Regional capitals in the header -> region code (the CNE's own region numbers, row above the names).
REGIONS = {"metropolitana": "rm", "arica": "r15", "iquique": "r01", "antofagasta": "r02", "copiapo": "r03",
           "la serena": "r04", "valparaiso": "r05", "rancagua": "r06", "talca": "r07", "chillan": "r16",
           "concepcion": "r08", "temuco": "r09", "valdivia": "r14", "puerto montt": "r10", "coyhaique": "r11",
           "punta arenas": "r12"}
ORDER = ["rm", "r15", "r01", "r02", "r03", "r04", "r05", "r06", "r07", "r16", "r08", "r09", "r14", "r10", "r11", "r12"]
LOW, HIGH = 50.0, 5000.0  # plausible pesos per liter
OUTLIER = 0.30  # largest distance from the other regions' median the same month
MIN_REGIONS = 5  # regions needed before a price is judged against the others
FORMAT = 2  # bump when the reader or its checks change: the workbook is read again even if its address has not changed


def workbook_link(html: str, page: str = PAGE) -> tuple[str, pd.Timestamp] | None:
    """(address, date in its name) of the newest workbook linked from the page, or None."""
    from bs4 import BeautifulSoup

    found = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        hit = WORKBOOK.search(a["href"])
        if hit:
            found.append((pd.Timestamp(hit.group(1)), urljoin(page, a["href"])))
    if not found:
        return None
    when, url = max(found)
    return url, when


def _price(value) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value or "").strip().replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return np.nan  # ND, NE, blank


def _date(value) -> pd.Timestamp | None:
    if isinstance(value, (pd.Timestamp, np.datetime64)) or hasattr(value, "year"):
        try:
            return pd.Timestamp(value).to_period("M").to_timestamp()
        except (ValueError, TypeError):
            return None
    return None


def read_sheet(rows: list[list]) -> pd.DataFrame:
    """One fuel's sheet as rows -> prices by month (rows) and region code (columns). Raises ValueError."""
    header = next((i for i, row in enumerate(rows[:20]) if any(_fold(str(c)).strip() == "fecha" for c in row)), None)
    if header is None:
        raise ValueError("no header row starting at 'Fecha'")
    head = rows[header]
    date_col = next(j for j, c in enumerate(head) if _fold(str(c)).strip() == "fecha")
    columns = {}
    for j, cell in enumerate(head):
        name = " ".join(_fold(str(cell)).split())
        if name in REGIONS:
            columns[REGIONS[name]] = j
    if "rm" not in columns or len(columns) < 10:
        raise ValueError(f"only {len(columns)} regions in the header")
    out = {}
    for row in rows[header + 1:]:
        when = _date(row[date_col]) if date_col < len(row) else None
        if when is None:
            continue
        out[when] = {code: (_price(row[j]) if j < len(row) else np.nan) for code, j in columns.items()}
    if not out:
        raise ValueError("no dated rows")
    frame = pd.DataFrame.from_dict(out, orient="index").reindex(columns=[c for c in ORDER if c in columns])
    frame.index.name = "month"
    return frame.sort_index()


def clean(frame: pd.DataFrame, fuel: str) -> tuple[pd.DataFrame, list[dict]]:
    """Prices out of range, or isolated spikes, set to missing, and the list of them. A spike is a price more than
    OUTLIER from the median of the other regions the same month and from the same region's own price in the months
    before and after (a region that is dearer for years, like Copiapó's kerosene in 2004-2010, is not a spike)."""
    raw = frame.copy()
    frame = frame.copy()
    dropped = []
    for code in raw.columns:
        own = raw[code]
        for when, value in own.items():
            if np.isnan(value):
                continue
            others = raw.loc[when].drop(code).dropna()
            if not LOW <= value <= HIGH:
                why = "out of range"
            elif len(others) >= MIN_REGIONS - 1 and abs(value / others.median() - 1) > OUTLIER:
                before, after = own[:when].iloc[:-1].dropna(), own[when:].iloc[1:].dropna()
                near = [s.iloc[k] for s, k in ((before, -1), (after, 0)) if len(s)]
                if near and not all(abs(value / n - 1) > OUTLIER for n in near):
                    continue
                why = f"{(value / others.median() - 1) * 100:+.0f}% from the other regions' median"
            else:
                continue
            frame.at[when, code] = np.nan
            dropped.append({"month": f"{when:%Y-%m}", "fuel": fuel, "region": code, "value": round(float(value), 2),
                            "why": why})
    dropped.sort(key=lambda r: (r["month"], r["region"]))
    return frame, dropped


def read_workbook(data: bytes) -> tuple[pd.DataFrame, list[dict]]:
    """Every fuel in one table: rows (month, fuel), columns the region codes, and the prices left out.
    Raises ValueError when the gasoline 93 or diesel sheet is missing or does not read."""
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts, dropped = [], []
    for name in book.sheetnames:
        folded = re.sub(r"[^a-z0-9]", "", _fold(name))
        fuel = next((key for prefix, key in FUELS.items() if folded.startswith(prefix)), None)
        if fuel is None:
            continue
        rows = [list(row) for row in book[name].iter_rows(values_only=True)]
        frame, out = clean(read_sheet(rows), fuel)
        dropped += out
        frame.insert(0, "fuel", fuel)
        parts.append(frame.reset_index())
    found = {p["fuel"].iloc[0] for p in parts}
    if not {"gasoline_93", "diesel"} <= found:
        raise ValueError(f"fuel sheets found: {sorted(found)}")
    table = pd.concat(parts, ignore_index=True).sort_values(["fuel", "month"]).reset_index(drop=True)
    return table, dropped


def national(table: pd.DataFrame, fuel: str) -> pd.DataFrame:
    """One fuel by month: the Región Metropolitana's price and the median of the regions that report."""
    part = table[table["fuel"] == fuel].set_index("month").drop(columns="fuel")
    part.index = pd.DatetimeIndex(part.index)
    regions = [c for c in ORDER if c in part.columns]
    return pd.DataFrame({"rm": part["rm"], "median": part[regions].median(axis=1),
                         "regions": part[regions].notna().sum(axis=1)}).sort_index()
