"""The US Treasury's daily par yield curve (home.treasury.gov), the yields the Fed's H.15 and FRED republish later.

H.15's Treasury constant maturities are read off this curve, so FRED's DGS2 and DGS10 carry the same numbers, but FRED
posts each day only the next business day after 16:15 New York time. Treasury posts the curve the same afternoon: the
monthly XML feed stamps each day's entry, at 20:44 to 20:56 UTC (15:44 to 15:56 in New York, 17:44 to 17:56 in
Santiago in its summer) in December 2026, and at 19:47 UTC on the half day of December 24. The curve comes from
indicative bid quotes the New York Fed takes at about 15:30. US government work, public domain.

The site keeps FRED's history and adds the days FRED does not have yet from here (``extend``). The file
data/treasury/par_yields.csv holds date, one column per tenor in TENORS and ``posted``, the feed's stamp for the day.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

import pandas as pd

FEED = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
        "?data=daily_treasury_yield_curve&field_tdr_date_value_month={month}")
TENORS = {"BC_3MONTH": "3m", "BC_2YEAR": "2y", "BC_5YEAR": "5y", "BC_10YEAR": "10y", "BC_30YEAR": "30y"}
FRED_TENOR = {"dgs2": "2y", "dgs5": "5y", "dgs10": "10y"}  # FRED file (data/fred/<name>.csv) -> column of the par curve
LOW, HIGH = -2.0, 25.0  # plausible yields, in percent
_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
    "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
}


def feed_url(month: date) -> str:
    return FEED.format(month=f"{month.year}{month.month:02d}")


def months_to_read(today: date) -> list[date]:
    """This month and the one before, so the first days of a month still see the last days of the previous one."""
    first = today.replace(day=1)
    previous = (pd.Timestamp(first) - pd.Timedelta(days=1)).date().replace(day=1)
    return [previous, first]


def parse_feed(data: bytes) -> pd.DataFrame:
    """One row per day of the feed: the tenors in TENORS (percent) and ``posted``, when Treasury stamped the entry."""
    root = ET.fromstring(data)
    rows = []
    for entry in root.findall("atom:entry", _NS):
        props = entry.find("atom:content/m:properties", _NS)
        if props is None:
            continue
        day = props.findtext("d:NEW_DATE", default="", namespaces=_NS)[:10]
        if not day:
            continue
        row = {"date": pd.Timestamp(day), "posted": entry.findtext("atom:updated", default="", namespaces=_NS)}
        for field, column in TENORS.items():
            text = props.findtext(f"d:{field}", default="", namespaces=_NS).strip()
            row[column] = float(text) if text else float("nan")
        rows.append(row)
    if not rows:
        raise ValueError("the Treasury feed has no entries")
    frame = pd.DataFrame(rows).set_index("date").sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    values = frame[list(TENORS.values())]
    mask = (values < LOW) | (values > HIGH)
    if mask.to_numpy().any():
        bad = values[mask].stack().dropna().head(3).to_dict()
        raise ValueError(f"Treasury yields outside {LOW}-{HIGH}%: {bad}")
    if frame[["2y", "10y"]].isna().all(axis=None):
        raise ValueError("the Treasury feed has no 2- or 10-year yields")
    return frame[list(TENORS.values()) + ["posted"]]


def merge(old: pd.DataFrame | None, new: pd.DataFrame) -> pd.DataFrame:
    """The kept days plus the new ones, a day read again replacing the old row (Treasury revises a day rarely)."""
    if old is None or old.empty:
        return new.sort_index()
    frame = pd.concat([old[~old.index.isin(new.index)], new]).sort_index()
    return frame[list(TENORS.values()) + ["posted"]]


def read(path) -> pd.DataFrame | None:
    try:
        frame = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    except FileNotFoundError:
        return None
    return frame if not frame.empty else None


def write(frame: pd.DataFrame, path) -> None:
    frame.to_csv(path, date_format="%Y-%m-%d", lineterminator="\n", float_format="%.2f")


def extend(fred: pd.Series | None, par: pd.DataFrame | None, tenor: str) -> pd.Series | None:
    """FRED's series with the par curve's days after FRED's last one (the same yields, posted a day sooner)."""
    if par is None or tenor not in par:
        return fred
    later = par[tenor].dropna()
    if fred is not None and len(fred):
        later = later[later.index > fred.index[-1]]
        return pd.concat([fred, later]).sort_index() if len(later) else fred
    return later if len(later) else None
