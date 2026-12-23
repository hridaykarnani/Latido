"""A daily estimate of the IPSA from an index fund's daily value published by the CMF.

The Banco Central publishes the IPSA only as a monthly average. The site reads the official daily closes from
the Santiago exchange's daily bulletins (chilelatido.bolsa) and falls back on this estimate without them. The CMF (Comisión para el Mercado Financiero) publishes every
mutual fund's daily value of a share ("valor cuota": Estadísticas > Fondos Mutuos > Patrimonio,
rentabilidad, partícipes y valor de la cuota), and its site allows reproducing its information
with the source named. The "ETF IT NOW MSCI IPSA" fund (Itaú, RUN 9019-0) follows the IPSA, so its
daily value, scaled each month so that its average equals the Banco Central's monthly IPSA, is a
daily estimate of the index built from official public data (like Econvitals' whole-market series,
which moves with an index fund between official quarter-end values).

The query page (fm.fm_bpr_dia.php, "Periodos por Fondo Mutuo") carries the numbers in its script:
obj_columns (dates, dd/mm/yyyy, every calendar day), obj_myrows (row labels, among them
"Valor cuota") and obj_data (one list per label, Chilean number format, a trailing comma).
"""

from __future__ import annotations

import json
import re
from datetime import date

import pandas as pd
import requests

from chilelatido.vintage import VintageStore
from chilelatido.web import USER_AGENT, check_url

QUERY_URL = "https://www.cmfchile.cl/sitio/estadisticas/fm.fm_bpr_dia.php"
IPSA_FUND = {"admins": "96980650", "ffmm": "9019", "name": "ETF IT NOW MSCI IPSA", "run": "9019-0"}
FIRST_DAY = date(2020, 1, 1)
_ARRAY = r"var\s+{name}\s*=\s*(\[[\s\S]*?\])\s*;"
QUIET = 0.003  # percent: a weekday that moves less than this only accrued fees (a holiday)


def _js_array(html: str, name: str):
    match = re.search(_ARRAY.format(name=name), html)
    if not match:
        raise ValueError(f"CMF page: {name} not found")
    text = re.sub(r",\s*\]", "]", match.group(1).replace("'", '"'))
    return json.loads(text)


def number(text) -> float:
    """A CMF number in Chilean format ('5.011,27'); blanks are NaN."""
    text = str(text).strip().replace(" ", "")
    if not text or text in {"-", "--"}:
        return float("nan")
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return float("nan")


def parse_fund_page(html: str, row: str = "Valor cuota") -> pd.Series:
    """One row of the fund query's grid (by default the value of a share), indexed by date."""
    columns = _js_array(html, "obj_columns")
    labels = [str(label).strip().lower() for label in _js_array(html, "obj_myrows")]
    data = _js_array(html, "obj_data")
    if row.lower() not in labels:
        raise ValueError(f"CMF page: no row {row!r} (rows: {labels})")
    values = data[labels.index(row.lower())]
    if len(values) != len(columns):
        raise ValueError(f"CMF page: {len(columns)} dates but {len(values)} values")
    days = pd.to_datetime(columns, format="%d/%m/%Y", errors="coerce")
    series = pd.Series([number(v) for v in values], index=days, dtype="float64")
    series = series[series.index.notna()].dropna()
    series.index.name = "date"
    return series[~series.index.duplicated(keep="last")].sort_index()


def fund_query(start: date, end: date, fund: dict = IPSA_FUND) -> dict:
    return {"admins": fund["admins"], "ffmm": fund["ffmm"], "dia2_select": start.day, "mes2": f"{start.month:02d}",
            "anno2": start.year, "dia3_select": end.day, "mes3": f"{end.month:02d}", "anno3": end.year, "lang": "es"}


def fetch_fund_values(start: date, end: date, session: requests.Session, store: VintageStore | None = None,
                      fund: dict = IPSA_FUND) -> pd.Series:
    """The fund's daily values between two dates (one request), archived raw before they are read."""
    url = check_url(QUERY_URL)
    response = session.get(url, params=fund_query(start, end, fund), timeout=90, headers={"User-Agent": USER_AGENT})
    if store is not None:
        store.save_bytes("web", f"cmf_fund_{fund['ffmm']}_{start:%Y%m%d}_{end:%Y%m%d}", response.content,
                         meta={"url": response.url, "status": response.status_code})
    response.raise_for_status()
    return parse_fund_page(response.content.decode(response.encoding or "utf-8", errors="replace"))


def trading_days(values: pd.Series) -> pd.Series:
    """Weekdays on which the fund's value moved more than fees alone would (holidays drop out)."""
    weekdays = values[values.index.dayofweek < 5]
    moved = (weekdays.pct_change() * 100).abs()
    return weekdays[(moved >= QUIET) | moved.isna()]


def scale_to_monthly(values: pd.Series, monthly_average: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Scale the fund so each month's average equals the Banco Central's monthly IPSA.

    Every trading day of a month the Banco Central has published is multiplied by the official
    average over the fund's average that month; after the last published month the last factor
    is kept, so the estimate moves with the fund. Returns the daily estimate and the factors.
    """
    days = trading_days(values)
    if days.empty or monthly_average is None or monthly_average.empty:
        return pd.Series(dtype="float64"), pd.Series(dtype="float64")
    month = days.index.to_period("M")
    official = monthly_average.set_axis(monthly_average.index.to_period("M"))
    factors = (official / days.groupby(month).mean()).dropna()
    if factors.empty:
        return pd.Series(dtype="float64"), factors
    factor = pd.Series(month.map(factors), index=days.index, dtype="float64").ffill()
    estimate = (days * factor).dropna()
    estimate.index.name = "date"
    return estimate, factors
