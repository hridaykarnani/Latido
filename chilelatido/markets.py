"""Daily closes of the IPSA from findic.cl.

The Banco Central publishes the IPSA in its statistical database only as a monthly average, and the
index's daily closes are licensed (S&P Dow Jones Indices until August 2026, MSCI since September 1,
2026). findic.cl, a Chilean site of economic indicators, offers them through a free public API (no
key, "de libre uso para que cualquiera pueda integrarlos en su aplicación o página web", as its
documentation says): the Banco Central's daily series from January 2, 1989 to August 31, 2026 and
another provider's closes since. Like Econvitals with the S&P 500, Latido shows the closes on the
site and does not commit or publish the file: it lives in data/licensed/ (gitignored) and, in GitHub
Actions, in the site workflow's cache.

Yahoo Finance, the first source tried, answers HTTP 429 to GitHub's runners; making the request look
like a browser to get past that was blocked by a safety check, so the reader makes plain requests
that say who is asking (``USER_AGENT``).

API (https://findic.cl/docs/endpoints/): GET /api/ipsa gives the last 31 records, /api/ipsa/<year>
a whole year; the JSON carries ``codigo``, ``nombre``, ``unidad_medida`` and ``serie``, a list of
``{"fecha": "YYYY-MM-DD", "valor": number}``.
"""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

from chilelatido.web import USER_AGENT

LATEST_URL = "https://findic.cl/api/ipsa"
YEAR_URL = "https://findic.cl/api/ipsa/{year}"
FIRST_YEAR = 1989
SOURCE = "findic.cl"
# A close outside this range is a broken response, not a market move (the index's early values are on older bases, in
# the tens and hundreds; it was about 11,700 at its 2026 high).
PLAUSIBLE = (1.0, 100_000.0)


def parse_findic(payload: dict) -> pd.Series:
    """Daily closes from a findic.cl response, oldest first. Refuses a response for another indicator."""
    if payload.get("codigo") != "ipsa":
        raise ValueError(f"findic.cl: expected the IPSA, got {payload.get('codigo')!r}")
    rows = payload.get("serie")
    if not isinstance(rows, list):
        raise ValueError("findic.cl: no 'serie' list")
    if not rows:
        return pd.Series(dtype="float64", name="close").rename_axis("date")
    frame = pd.DataFrame(rows)
    if not {"fecha", "valor"} <= set(frame.columns):
        raise ValueError("findic.cl: entries lack 'fecha' or 'valor'")
    days = pd.to_datetime(frame["fecha"].astype(str).str[:10], format="%Y-%m-%d", errors="coerce")
    values = pd.to_numeric(frame["valor"], errors="coerce")
    series = pd.Series(values.to_numpy(dtype="float64"), index=days).dropna()
    series = series[series.index.notna()]
    series = series[~series.index.duplicated(keep="last")].sort_index()
    low, high = PLAUSIBLE
    if ((series < low) | (series > high)).any():
        raise ValueError("findic.cl: closes outside a plausible range")
    series.index.name = "date"
    return series.rename("close")


def _get(session: requests.Session, url: str, tries: int = 3) -> dict:
    error: Exception | None = None
    for attempt in range(tries):
        try:
            response = session.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=30)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            error = exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"findic.cl failed for {url}: {type(error).__name__}: {str(error)[:200]}")


def fetch_closes(years: list[int] | None = None, session: requests.Session | None = None,
                 pause: float = 1.0) -> pd.Series:
    """The latest 31 closes, plus every close of each year in ``years`` (one request per year, spaced by ``pause``)."""
    session = session or requests.Session()
    parts = [parse_findic(_get(session, LATEST_URL))]
    for year in years or []:
        time.sleep(pause)
        parts.append(parse_findic(_get(session, YEAR_URL.format(year=year))))
    parts = [p for p in parts if len(p)]
    if not parts:
        raise RuntimeError("findic.cl returned no closes")
    out = pd.concat(parts)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out.index.name = "date"
    return out.rename("close")


def largest_moves(series: pd.Series, n: int = 5) -> pd.Series:
    """The ``n`` largest day-to-day changes in percent, to spot a change of base or a broken value."""
    moves = (series / series.shift(1) - 1).dropna() * 100
    return moves.reindex(moves.abs().sort_values(ascending=False).index[:n])


def history_years(today: date | None = None) -> list[int]:
    today = today or date.today()
    return list(range(FIRST_YEAR, today.year + 1))


def read_closes(path: str | Path, column: str = "close") -> pd.Series | None:
    path = Path(path)
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    series = pd.to_numeric(frame[column], errors="coerce").set_axis(frame["date"]).dropna().sort_index()
    return series if len(series) else None


def read_meta(path: str | Path) -> dict:
    """The JSON written beside a closes file by write_closes, or {}."""
    meta = Path(path).with_suffix(".json")
    try:
        return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    except ValueError:
        return {}


def merge_closes(old: pd.Series | None, new: pd.Series) -> pd.Series:
    """New closes win on the days both have; days only the old file has are kept."""
    if old is None or old.empty:
        return new
    merged = pd.concat([old[~old.index.isin(new.index)], new]).sort_index()
    merged.index.name = "date"
    return merged


def write_closes(series: pd.Series, path: str | Path, meta: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    series.rename("close").rename_axis("date").to_frame().to_csv(path, date_format="%Y-%m-%d")
    path.with_suffix(".json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
