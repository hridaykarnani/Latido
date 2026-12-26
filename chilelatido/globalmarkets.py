"""World market indicators for Internacional, Mercados globales, read from their publishers.

- VIX: Cboe's daily history (cdn.cboe.com, VIX_History.csv: DATE as MM/DD/YYYY, OPEN, HIGH, LOW, CLOSE), since 1990.
- S&P 500: the St. Louis Fed's FRED copy (series SP500), which S&P Dow Jones Indices licenses to it for ten years.
- Bitcoin: Coinbase Exchange's public daily candles for BTC-USD (each closes at 24:00 UTC), in pages of 300 days.
- The US 10-year and 2-year Treasury yields (DGS10 and DGS2, from the Federal Reserve's H.15) and the Fed's nominal
  broad dollar index (DTWEXBGS, H.10), from FRED. The 2-year yield feeds the peso attribution (Chile's 2-year swap rate
  minus it).

- Global financial indicators for the financial conditions index, both public domain and committed under data/global/:
  the Federal Reserve Board's excess bond premium (EBP, Gilchrist and Zakrajšek, monthly since 1973: ebp_csv.csv with
  date, gz_spread, ebp, est_prob) and the Office of Financial Research's financial stress index (OFR FSI, daily since
  2000: fsi.csv with the index and the contributions of its five categories and three regions, which add up to it).

The VIX, the S&P 500 and bitcoin are market data their owners license: like the IPSA's closes they are shown on the
site but neither committed nor offered for download (data/licensed/, kept in the site workflow's cache). The three
Federal Reserve series are public domain and committed under data/fred/.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import pandas as pd

VIX_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
COINBASE_URL = ("https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400"
                "&start={start}T00:00:00Z&end={end}T00:00:00Z")
BITCOIN_START = date(2015, 7, 20)  # Coinbase's first BTC-USD candles
PAGE_DAYS = 299  # Coinbase answers at most 300 candles a request
EBP_URL = "https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv"
OFR_FSI_URL = "https://www.financialresearch.gov/financial-stress-index/data/fsi.csv"
# The OFR file's columns as written under data/global/ofr_fsi.csv: the index, its five categories, its three regions.
OFR_COLUMNS = {"OFR FSI": "fsi", "Credit": "credit", "Equity valuation": "equity_valuation", "Safe assets": "safe_assets",
               "Funding": "funding", "Volatility": "volatility", "United States": "united_states",
               "Other advanced economies": "other_advanced", "Emerging markets": "emerging"}


@dataclass(frozen=True)
class Source:
    key: str  # file name under data/licensed/ or data/fred/
    name: str
    licensed: bool
    low: float  # plausible range of a value, to refuse a broken file
    high: float


SOURCES = {
    "vix": Source("vix_daily", "Cboe", True, 5, 150),
    "sp500": Source("sp500_daily", "FRED (S&P Dow Jones Indices)", True, 500, 100_000),
    "bitcoin": Source("bitcoin_daily", "Coinbase", True, 1, 10_000_000),
    "us_10y": Source("dgs10", "FRED (Federal Reserve, H.15)", False, -2, 25),
    "usd_broad": Source("dtwexbgs", "FRED (Federal Reserve, H.10)", False, 50, 250),
    "us_2y": Source("dgs2", "FRED (Federal Reserve, H.15)", False, -2, 25),
    "us_5y": Source("dgs5", "FRED (Federal Reserve, H.15)", False, -2, 25),
    "usd_broad_goods": Source("dtwexb", "FRED (Federal Reserve, H.10)", False, 50, 250),
    "us_real_10y": Source("dfii10", "FRED (Federal Reserve, H.15)", False, -5, 10),
}
FRED_IDS = {"sp500": "SP500", "us_10y": "DGS10", "usd_broad": "DTWEXBGS", "us_2y": "DGS2", "usd_broad_goods": "DTWEXB",
            "us_real_10y": "DFII10", "us_5y": "DGS5"}
# The Federal Reserve's public-domain series, committed under data/fred/. DTWEXB, the broad dollar index for goods
# (1995 to 2019), carries the dollar index back before DTWEXBGS starts in 2006, and DFII10 is the 10-year TIPS yield.
# DGS5, the 5-year Treasury yield, is the benchmark for Chile's 5-year local-currency sovereign spread (the FCI).
PUBLIC = ("us_10y", "usd_broad", "us_2y", "usd_broad_goods", "us_real_10y", "us_5y")


def _checked(series: pd.Series, source: Source) -> pd.Series:
    series = series.dropna().sort_index()
    series = series[~series.index.duplicated(keep="last")]
    if series.empty:
        raise ValueError(f"{source.key}: no values")
    bad = series[(series < source.low) | (series > source.high)]
    if len(bad):
        raise ValueError(f"{source.key}: {len(bad)} values outside {source.low}-{source.high}, e.g. "
                         f"{bad.index[0].date()} {bad.iloc[0]}")
    series.index.name = "date"
    return series.rename("close")


def parse_vix(text: str) -> pd.Series:
    """Cboe's VIX history: the close by day."""
    frame = pd.read_csv(io.StringIO(text))
    columns = {c.strip().upper(): c for c in frame.columns}
    if "DATE" not in columns or "CLOSE" not in columns:
        raise ValueError(f"vix: unexpected columns {list(frame.columns)}")
    days = pd.to_datetime(frame[columns["DATE"]], format="%m/%d/%Y", errors="coerce")
    closes = pd.to_numeric(frame[columns["CLOSE"]], errors="coerce")
    keep = days.notna()
    return _checked(pd.Series(closes[keep].to_numpy(), index=days[keep]), SOURCES["vix"])


def parse_fred(text: str, key: str) -> pd.Series:
    """A FRED graph CSV (observation_date or DATE, then the series), with '.' or blanks for days without a value."""
    frame = pd.read_csv(io.StringIO(text), na_values=["."])
    if frame.shape[1] < 2:
        raise ValueError(f"{key}: unexpected columns {list(frame.columns)}")
    date_col = next((c for c in frame.columns if c.lower() in ("observation_date", "date")), None)
    value_col = FRED_IDS[key] if FRED_IDS[key] in frame.columns else frame.columns[1]
    if date_col is None:
        raise ValueError(f"{key}: no date column in {list(frame.columns)}")
    series = pd.Series(pd.to_numeric(frame[value_col], errors="coerce").to_numpy(),
                       index=pd.to_datetime(frame[date_col], errors="coerce"))
    return _checked(series[series.index.notna()], SOURCES[key])


def parse_ebp(text: str) -> pd.DataFrame:
    """The Fed Board's excess bond premium file (date, gz_spread, ebp, est_prob, one row a month): gz_spread and ebp in
    percentage points, by the first day of each month. Refuses a file without those columns or with values out of range
    (the GZ spread between 0 and 15, the EBP between -3 and 8, the widest since 1973 being about 3 in late 2008)."""
    frame = pd.read_csv(io.StringIO(text))
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    missing = {"date", "gz_spread", "ebp"} - set(frame.columns)
    if missing:
        raise ValueError(f"ebp: missing columns {sorted(missing)} in {list(frame.columns)}")
    out = frame[["gz_spread", "ebp"]].apply(pd.to_numeric, errors="coerce")
    out.index = pd.to_datetime(frame["date"], errors="coerce")
    out = out[out.index.notna()].dropna(how="all").sort_index()
    out = out[~out.index.duplicated(keep="last")]
    if len(out) < 120:
        raise ValueError(f"ebp: only {len(out)} months")
    if ((out["gz_spread"] < 0) | (out["gz_spread"] > 15)).any() or ((out["ebp"] < -3) | (out["ebp"] > 8)).any():
        raise ValueError("ebp: values out of range")
    if (out.index.day != 1).any():
        raise ValueError("ebp: dates that are not the first of a month")
    out.index.name = "date"
    return out


def parse_ofr_fsi(text: str) -> pd.DataFrame:
    """The OFR financial stress index file, one row a US trading day: the index (zero at average stress), its five
    categories and its three regions, renamed as in OFR_COLUMNS. Each set of parts adds up to the index (within the file's
    rounding, 0.02), which must hold on at least 99% of the days with all of them, and values must lie between -15 and 40 (the peak was
    about 29 in late 2008)."""
    frame = pd.read_csv(io.StringIO(text))
    frame.columns = [str(c).strip() for c in frame.columns]
    missing = (set(OFR_COLUMNS) | {"Date"}) - set(frame.columns)
    if missing:
        raise ValueError(f"ofr_fsi: missing columns {sorted(missing)}")
    out = frame[list(OFR_COLUMNS)].apply(pd.to_numeric, errors="coerce").rename(columns=OFR_COLUMNS)
    out.index = pd.to_datetime(frame["Date"], errors="coerce")
    out = out[out.index.notna()].dropna(subset=["fsi"]).sort_index()
    out = out[~out.index.duplicated(keep="last")]
    if len(out) < 1000:
        raise ValueError(f"ofr_fsi: only {len(out)} days")
    if ((out < -15) | (out > 40)).any().any():
        raise ValueError("ofr_fsi: values out of range")
    for parts in (["credit", "equity_valuation", "safe_assets", "funding", "volatility"],
                  ["united_states", "other_advanced", "emerging"]):
        full = out[parts].notna().all(axis=1)
        gap = (out.loc[full, parts].sum(axis=1) - out.loc[full, "fsi"]).abs()
        if len(gap) and (gap > 0.02).mean() > 0.01:
            raise ValueError(f"ofr_fsi: {', '.join(parts)} miss the index by more than 0.02 on "
                             f"{(gap > 0.02).mean():.1%} of days")
    out.index.name = "date"
    return out


def parse_candles(payload: str | bytes | list) -> pd.Series:
    """Coinbase's candles, [time, low, high, open, close, volume] with time the day's start in Unix seconds (UTC):
    each day's close."""
    rows = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
    if not isinstance(rows, list):
        raise ValueError(f"bitcoin: unexpected answer {str(rows)[:120]}")
    if not rows:
        return pd.Series(dtype=float, name="close")
    days = pd.to_datetime([int(r[0]) for r in rows], unit="s").normalize()
    return _checked(pd.Series([float(r[4]) for r in rows], index=days), SOURCES["bitcoin"])


def candle_windows(start: date, end: date) -> list[tuple[date, date]]:
    """[start, end] in windows Coinbase accepts (at most 300 daily candles each), newest first."""
    out, right = [], end
    while right >= start:
        left = max(start, right - timedelta(days=PAGE_DAYS))
        out.append((left, right))
        right = left - timedelta(days=1)
    return out


def coinbase_url(left: date, right: date) -> str:
    # The end is exclusive at 00:00: ask for the day after, so the window's last day comes with it.
    return COINBASE_URL.format(start=left.isoformat(), end=(right + timedelta(days=1)).isoformat())


def completed_days(series: pd.Series, today: date) -> pd.Series:
    """Drop today's candle: it is still moving until 24:00 UTC."""
    return series[series.index < pd.Timestamp(today)]


def changes(series: pd.Series, day: pd.Timestamp, days: int) -> float:
    """Percent change from the last value on or before ``days`` earlier (at most a week before that)."""
    target = day - pd.Timedelta(days=days)
    earlier = series[(series.index <= target) & (series.index > target - pd.Timedelta(days=7))]
    return float((series[day] / earlier.iloc[-1] - 1) * 100) if len(earlier) else float("nan")


def utc_today() -> date:
    return datetime.now(timezone.utc).date()
