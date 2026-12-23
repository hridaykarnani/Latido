"""Daily closes of the IPSA from Yahoo Finance.

The Banco Central publishes the IPSA only as a monthly average, and the index's daily closes
are licensed (S&P Dow Jones Indices until August 2026, MSCI since September 1, 2026). Like
Econvitals, which reads the S&P 500's daily closes from Yahoo Finance's chart file (^GSPC) and
keeps that file out of its public replication package, ChileLatido reads ^IPSA from the same
endpoint, shows it on the site, and does not commit or publish the file: it lives in
data/licensed/ (gitignored) and, in GitHub Actions, in the site workflow's cache.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
SYMBOL = "^IPSA"
FIRST_DAY = "2002-01-01"
# Yahoo answers scripts that look like a browser more reliably.
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/126.0 Safari/537.36", "Accept": "application/json"}


def parse_chart(payload: dict, now: float | None = None) -> tuple[pd.Series, dict]:
    """Daily closes from Yahoo's chart JSON, dated in the exchange's time zone.

    Drops the current day while the market is still open (its row is not a close yet), as
    Econvitals does. Returns the closes and the metadata Yahoo sends (symbol, time zone, ...).
    """
    chart = payload.get("chart") or {}
    if chart.get("error"):
        raise ValueError(f"Yahoo chart error: {chart['error']}")
    result = (chart.get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        raise ValueError("Yahoo chart: no data")
    meta = result.get("meta") or {}
    zone = meta.get("exchangeTimezoneName") or "America/Santiago"
    closes = (result.get("indicators") or {}).get("quote", [{}])[0].get("close") or []
    days = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert(zone).tz_localize(None).normalize()
    series = pd.Series(closes, index=days, dtype="float64").dropna()
    series = series[~series.index.duplicated(keep="last")].sort_index()
    end = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("end")
    if end and (now if now is not None else time.time()) < end:
        today = pd.Timestamp(end, unit="s", tz="UTC").tz_convert(zone).tz_localize(None).normalize()
        series = series.drop(today, errors="ignore")
    series.index.name = "date"
    return series, meta


def fetch_with_yfinance(symbol: str = SYMBOL, first_day: str = FIRST_DAY) -> tuple[pd.Series, dict]:
    """Daily closes through the yfinance package (the Python counterpart of R's quantmod and tidyquant)."""
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    history = ticker.history(start=first_day, interval="1d", auto_adjust=False, actions=False)
    if history is None or history.empty or "Close" not in history:
        raise ValueError("yfinance: no data")
    meta = dict(ticker.history_metadata or {})
    index = history.index
    if getattr(index, "tz", None) is not None:
        index = index.tz_convert(meta.get("exchangeTimezoneName") or "America/Santiago").tz_localize(None)
    closes = pd.Series(history["Close"].to_numpy(dtype="float64"), index=index.normalize()).dropna()
    closes = closes[~closes.index.duplicated(keep="last")].sort_index()
    end = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("end")
    if end and time.time() < end:  # the session is still open: today's row is not a close yet
        today = pd.Timestamp(end, unit="s", tz="UTC").tz_convert(meta.get("exchangeTimezoneName") or "America/Santiago")
        closes = closes.drop(today.tz_localize(None).normalize(), errors="ignore")
    closes.index.name = "date"
    meta["fetched_with"] = "yfinance"
    return closes, meta


def fetch_closes(symbol: str = SYMBOL, first_day: str = FIRST_DAY, session: requests.Session | None = None,
                 tries: int = 3) -> tuple[pd.Series, dict]:
    """All daily closes of ``symbol`` since ``first_day``: through yfinance when it is installed,
    else one plain request to the chart endpoint (retried on failure)."""
    try:
        return fetch_with_yfinance(symbol, first_day)
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001 - fall back to the plain request below
        print(f"yfinance failed: {type(exc).__name__}: {str(exc)[:160]}")
    session = session or requests.Session()
    start = int(datetime.fromisoformat(first_day).replace(tzinfo=timezone.utc).timestamp())
    params = {"period1": start, "period2": int(time.time()) // 86400 * 86400 + 86400, "interval": "1d",
              "includePrePost": "false", "events": "history"}
    error: Exception | None = None
    for attempt in range(tries):
        try:
            response = session.get(CHART_URL.format(symbol=requests.utils.quote(symbol)), params=params,
                                   headers=HEADERS, timeout=30)
            response.raise_for_status()
            return parse_chart(response.json())
        except (requests.RequestException, ValueError) as exc:
            error = exc
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Yahoo Finance failed for {symbol}: {type(error).__name__}: {str(error)[:200]}")


def read_closes(path: str | Path, column: str = "close") -> pd.Series | None:
    path = Path(path)
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    series = pd.to_numeric(frame[column], errors="coerce").set_axis(frame["date"]).dropna().sort_index()
    return series if len(series) else None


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
