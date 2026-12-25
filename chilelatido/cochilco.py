"""Copper on the London Metal Exchange (LME) from the Comisión Chilena del Cobre (Cochilco).

- La Rueda (``LISTING``, "La Rueda Diaria"): one PDF per LME trading day with the official cash settlement price
  ("Contado") and the three-month price ("Futuro 3 Meses") of grade A copper, in US cents a pound and US$ a tonne, each
  with its change on the day before, plus COMEX, Shanghai, stocks, other metals and lithium. The LME sets its official
  prices at about 12:30 to 13:00 in London (9:30 to 10:00 in Santiago in its summer), and Cochilco made the PDFs of
  December 23 and 24, 2026 at 10:18 and 10:17 Santiago time (the files' own creation dates), so a day's price is out
  by about 10:30.
- The monthly summary (``MONTHLY_LISTING``, "Resumen precios diarios B.M.L. cobre grado A"): every trading day of a
  month in one PDF, made the first business day of the next (December 1, 2026 at 9:17 for November).

Both list their files in a WP File Download tree: links with class ``wpfd-file-link``, titled "Rueda DD-MM-YYYY" and
"<Mes> <año>". The prices come from LSEG, as La Rueda's footnote says, and Cochilco authorizes reproduction citing it:
"Se autoriza la reproducción total o parcial, citando la fuente "Comisión Chilena del Cobre" y/o "Cochilco"".

The output, data/cochilco/copper.csv, has one row per trading day: date, cash_clb and three_month_clb (US cents a
pound), cash_usd_t and three_month_usd_t (US$ a tonne) and the file it came from (``kind``: "mensual" or "diaria"),
the monthly summary taking precedence over a day's Rueda when both have the day.
"""

from __future__ import annotations

import re
from datetime import date

import pandas as pd

LISTING = "https://www.cochilco.cl/web/la-rueda-diaria/"
MONTHLY_LISTING = "https://www.cochilco.cl/web/la-rueda-mensual/"
MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
LB_PER_TONNE = 2204.62262
COLUMNS = ["cash_clb", "three_month_clb", "cash_usd_t", "three_month_usd_t", "kind"]
LOW, HIGH = 100.0, 2000.0  # plausible cash prices in US cents a pound (1.00 to 20.00 dollars)

_NUMBER = r"-?\d{1,3}(?:\.\d{3})*,\d+"
_DAY_TITLE = re.compile(r"Rueda\s+(\d{1,2})-(\d{1,2})-(\d{4})", re.I)
_MONTH_TITLE = re.compile(r"^\s*(" + "|".join(MONTHS) + r")\s*(\d{4})\s*$", re.I)
_DATE_LINE = re.compile(r"(" + "|".join(MONTHS) + r")\s+(\d{1,2}),\s+(\d{4})", re.I)
_MONTH_HEAD = re.compile(r"(" + "|".join(MONTHS) + r")\s*[-/]?\s*(\d{4})", re.I)


def number(text: str) -> float:
    """A Chilean-format number: "14.380,0" -> 14380.0, "-0,06" -> -0.06."""
    return float(text.replace(".", "").replace(",", "."))


def _links(html: str) -> list[tuple[str, str]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select("a.wpfd-file-link[href]"):
        title = a.get("title") or a.get_text(" ", strip=True)
        out.append((title.strip(), a["href"].strip()))
    return out


def daily_links(html: str) -> list[tuple[date, str]]:
    """Every La Rueda the listing links to, as (date, url), newest first, one per date (the last upload wins)."""
    found: dict[date, str] = {}
    for title, url in _links(html):
        m = _DAY_TITLE.search(title)
        if not m or not url.lower().endswith(".pdf"):
            continue
        day, month, year = (int(g) for g in m.groups())
        try:
            when = date(year, month, day)
        except ValueError:
            continue
        found.setdefault(when, url)
    return sorted(found.items(), reverse=True)


def monthly_links(html: str) -> list[tuple[date, str]]:
    """Every monthly summary the listing links to, as (first day of the month, url), newest first."""
    found: dict[date, str] = {}
    for title, url in _links(html):
        m = _MONTH_TITLE.match(title.replace("\xa0", " ")) or _MONTH_TITLE.match(re.sub(r"(\D)(\d{4})", r"\1 \2", title))
        if not m or not url.lower().endswith(".pdf"):
            continue
        found.setdefault(date(int(m.group(2)), MONTHS[m.group(1).lower()], 1), url)
    return sorted(found.items(), reverse=True)


def _check(row: dict) -> dict:
    cash = row["cash_clb"]
    if not LOW <= cash <= HIGH:
        raise ValueError(f"copper's cash price {cash} ¢/lb on {row.get('date')} is out of range")
    if row.get("cash_usd_t") and abs(row["cash_usd_t"] / LB_PER_TONNE * 100 - cash) > 0.02:
        raise ValueError(f"{row.get('date')}: {row['cash_usd_t']} US$/t is not {cash} ¢/lb")
    return row


def parse_rueda(text: str) -> dict | None:
    """The copper prices of one La Rueda: its date and the cash and three-month prices. None for a day the LME was
    closed (the cash line carries no number)."""
    m = _DATE_LINE.search(text)
    if not m:
        raise ValueError("no date in La Rueda")
    when = date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    copper = text[m.end():]
    end = copper.find("OTROS METALES")
    copper = copper[:end] if end > 0 else copper
    cash = re.findall(rf"Contado\s+({_NUMBER})", copper)
    future = re.findall(rf"Futuro\s+3\s+[Mm]eses\s+({_NUMBER})", copper)
    if not cash:
        if re.search(r"Contado\s+Feriado", copper, re.I):
            return None
        raise ValueError(f"no cash price in La Rueda of {when}")
    # Cents a pound and dollars a tonne, in whichever order the layout prints them (a tonne is 22 times a pound's cents)
    cash_lb, cash_t = _by_unit([number(x) for x in cash[:2]])
    future_lb, future_t = _by_unit([number(x) for x in future[:2]])
    row = {"date": pd.Timestamp(when), "cash_clb": cash_lb, "three_month_clb": future_lb, "cash_usd_t": cash_t,
           "three_month_usd_t": future_t, "kind": "diaria"}
    return _check(row)


def _by_unit(values: list[float]) -> tuple[float, float]:
    """(cents a pound, dollars a tonne) from one or two printed values of the same price."""
    nan = float("nan")
    if not values:
        return nan, nan
    if len(values) == 1:
        return (values[0], nan) if values[0] <= HIGH else (values[0] / LB_PER_TONNE * 100, values[0])
    low, high = sorted(values)
    return low, high


def parse_monthly(text: str) -> pd.DataFrame:
    """Every trading day of a monthly summary: cash and three-month prices, US$ a tonne and US cents a pound.

    Each day's row prints the cash and three-month prices in US$ a tonne, the contango or backwardation (left blank
    some days, as March 31, 2025) and both prices again in cents a pound. The prices in cents are matched to the
    tonne prices by their ratio rather than by position, so a blank column does not shift them. Holidays print
    "Feriado" or dashes and give no row."""
    head = _MONTH_HEAD.search(text[:2000])
    if not head:
        raise ValueError("no month in the monthly summary")
    year, month = int(head.group(2)), MONTHS[head.group(1).lower()]
    rows = []
    for m in re.finditer(r"^[ \t]*(\d{1,2})[ \t]+(.+)$", text, re.M):  # one line: a blank day stays blank
        values = [number(x) for x in re.findall(_NUMBER, m.group(2))]
        if len(values) < 3 or values[0] < 1000 or values[1] < 1000:
            continue  # not a day's row: a holiday, the inventories or a footnote
        try:
            when = date(year, month, int(m.group(1)))
        except ValueError:
            continue
        cash_t, future_t, rest = values[0], values[1], values[2:]
        cash_lb = _matching(rest, cash_t)
        future_lb = _matching([v for v in rest if v != cash_lb], future_t)
        if cash_lb is None:
            raise ValueError(f"{when}: no price in cents a pound matches {cash_t} US$ a tonne")
        row = {"date": pd.Timestamp(when), "cash_usd_t": cash_t, "three_month_usd_t": future_t, "cash_clb": cash_lb,
               "three_month_clb": future_lb if future_lb is not None else round(future_t / LB_PER_TONNE * 100, 3),
               "kind": "mensual"}
        rows.append(_check(row))
    if not rows:
        raise ValueError(f"no days in the monthly summary of {year}-{month:02d}")
    frame = pd.DataFrame(rows).set_index("date").sort_index()
    if frame.index.duplicated().any():
        raise ValueError(f"a day appears twice in the monthly summary of {year}-{month:02d}")
    return frame[COLUMNS]


def _matching(candidates: list[float], tonne: float) -> float | None:
    """The candidate that is ``tonne`` US$ a tonne in cents a pound (within 0.02 cents), if any."""
    target = tonne / LB_PER_TONNE * 100
    close = [v for v in candidates if abs(v - target) <= 0.02]
    return min(close, key=lambda v: abs(v - target)) if close else None


def merge(old: pd.DataFrame | None, new: pd.DataFrame) -> pd.DataFrame:
    """Old and new rows by date: a monthly summary's row replaces a day's Rueda, never the other way round."""
    if old is None or old.empty:
        frame = new
    else:
        keep_old = old[~old.index.isin(new.index)]
        both = new.index.intersection(old.index)
        stale = [d for d in both if old.at[d, "kind"] == "mensual" and new.at[d, "kind"] == "diaria"]
        frame = pd.concat([keep_old, new.drop(index=stale), old.loc[stale]])
    frame = frame.sort_index()
    return frame[~frame.index.duplicated(keep="last")][COLUMNS]


def read(path) -> pd.DataFrame | None:
    try:
        frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    except FileNotFoundError:
        return None
    return frame[COLUMNS] if not frame.empty else None


def write(frame: pd.DataFrame, path) -> None:
    frame[COLUMNS].to_csv(path, date_format="%Y-%m-%d", lineterminator="\n", float_format="%.3f")


def cash_usd_lb(frame: pd.DataFrame | None) -> pd.Series | None:
    """The cash price in US dollars a pound, by LME trading day."""
    if frame is None or frame.empty:
        return None
    return (frame["cash_clb"].dropna() / 100).rename("copper")
