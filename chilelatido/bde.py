"""Client for the Banco Central de Chile's BDE (Base de Datos Estadisticos) REST API.

Reference: https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/documentacion.html

Facts this module relies on (BCCh API help page and the BCCh's own `bcchapi` package, v1.3.0):
- Authentication is an API Key Token sent as the ``token`` query parameter.
- At most 5 distinct series per second per account; no daily cap.
- ``GetSeries`` returns ``Series.Obs``: a list of
  ``{"indexDateString": "DD-MM-YYYY", "value": "123.4" or "NaN", "statusCode": ...}``.
- ``SearchSeries`` returns ``SeriesInfos``: one dict per series with ``seriesId``,
  ``frequencyCode``, ``spanishTitle``, ``englishTitle``, ``firstObservation``,
  ``lastObservation``, ``updatedAt`` and ``createdAt`` (dates as "DD-MM-YYYY").
- Negative ``Codigo`` values are errors: -5 invalid credentials, -50 series not found,
  -1 invalid date or frequency.

The token travels in the URL, so every message that could contain a URL is redacted, and
errors are raised without chaining the original exception (whose text holds the URL).
"""

from __future__ import annotations

import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

import pandas as pd
import requests

BASE_URL = "https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx"
TOKEN_ENV_VARS = ("BCCHAPI_TOKEN", "BDE_TOKEN")  # bcchapi itself reads BCCHAPI_TOKEN
FREQUENCIES = ("DAILY", "MONTHLY", "QUARTERLY", "ANNUAL")
CATALOG_DATE_COLUMNS = ("firstObservation", "lastObservation", "updatedAt", "createdAt")


class BDEError(RuntimeError):
    """The BDE API returned an error or could not be reached."""


class InvalidCredentials(BDEError):
    """Missing or rejected token (BDE code -5)."""


class SeriesNotFound(BDEError):
    """Unknown series code (BDE code -50)."""


class InvalidRequest(BDEError):
    """Bad date or frequency (BDE code -1)."""


def get_token() -> str:
    """Read the token from the environment. Never hard-code it, commit it or paste it into chat."""
    for name in TOKEN_ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    raise InvalidCredentials(
        "No BDE token found. Set the BCCHAPI_TOKEN environment variable (see README)."
    )


_TOKEN_IN_URL = re.compile(r"(token=)[^&\s'\"]+", flags=re.IGNORECASE)


def redact(text: str, token: str | None = None) -> str:
    """Remove the token from a message, both as a literal and as a URL parameter."""
    if not text:
        return text
    if token:
        text = text.replace(token, "***")
    return _TOKEN_IN_URL.sub(r"\1***", text)


class RateLimiter:
    """Spaces requests so there are at most ``rate`` per second.

    The BCCh allows 5 distinct series per second per account; 4 leaves headroom.
    """

    def __init__(
        self,
        rate: float = 4.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self.min_interval = 1.0 / rate
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            delay = self.min_interval - (self._clock() - self._last)
            if delay > 0:
                self._sleep(delay)
        self._last = self._clock()


@dataclass
class SeriesResult:
    """One series as returned by GetSeries."""

    code: str
    title_es: str
    title_en: str
    data: pd.Series  # float64 values on a DatetimeIndex named "date"; missing values are NaN
    status: pd.Series  # the API's statusCode for each observation
    raw: dict = field(repr=False)


def _to_float(value: Any) -> float:
    if value is None:
        return math.nan
    text = str(value).strip()
    if text == "" or text.lower() == "nan":
        return math.nan
    try:
        return float(text)
    except ValueError:
        raise BDEError(f"Non-numeric value from the BDE: {text!r}") from None


def _fmt_date(value: str | date | datetime) -> str:
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    text = str(value)
    datetime.strptime(text, "%Y-%m-%d")  # raises ValueError on any other format
    return text


def check_response(payload: dict, code: str | None = None) -> None:
    """Raise the matching error when ``Codigo`` is negative."""
    status = payload.get("Codigo")
    if status is None or int(status) >= 0:
        return
    status = int(status)
    description = payload.get("Descripcion") or ""
    label = f" for {code!r}" if code else ""
    if status == -5:
        raise InvalidCredentials(f"Token rejected by the BDE{label} (code -5: {description}).")
    if status == -50:
        raise SeriesNotFound(f"Series not found{label} (code -50: {description}).")
    if status == -1:
        raise InvalidRequest(f"Invalid date or frequency{label} (code -1: {description}).")
    raise BDEError(f"BDE error{label} (code {status}: {description}).")


def parse_getseries(payload: dict, code: str) -> SeriesResult:
    check_response(payload, code)
    series = payload.get("Series") or {}
    obs = series.get("Obs") or []
    index = pd.DatetimeIndex(
        pd.to_datetime([o["indexDateString"] for o in obs], format="%d-%m-%Y"), name="date"
    )
    series_id = series.get("seriesId") or code
    values = pd.Series(
        [_to_float(o.get("value")) for o in obs], index=index, name=series_id, dtype="float64"
    )
    status = pd.Series([o.get("statusCode") for o in obs], index=index, name="statusCode", dtype="object")
    return SeriesResult(
        code=series_id,
        title_es=series.get("descripEsp") or "",
        title_en=series.get("descripIng") or "",
        data=values,
        status=status,
        raw=payload,
    )


def parse_searchseries(payload: dict) -> pd.DataFrame:
    check_response(payload)
    frame = pd.DataFrame(payload.get("SeriesInfos") or [])
    for column in CATALOG_DATE_COLUMNS:
        if column in frame:
            frame[column] = pd.to_datetime(frame[column], format="%d-%m-%Y", errors="coerce")
    return frame


class BDEClient:
    """Thin, rate-limited client for the BDE REST API that archives every response."""

    def __init__(
        self,
        token: str | None = None,
        *,
        store=None,
        session: requests.Session | None = None,
        limiter: RateLimiter | None = None,
        timeout: float = 60.0,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token or get_token()
        self._store = store
        self._session = session or requests.Session()
        self._limiter = limiter or RateLimiter()
        self._timeout = timeout
        self._max_retries = max_retries
        self._sleep = sleep

    def __repr__(self) -> str:  # never show the token
        return f"BDEClient(store={self._store!r})"

    def _request(self, params: dict) -> dict:
        query = {"token": self._token, **params}
        last_error = "unknown error"
        for attempt in range(self._max_retries + 1):
            self._limiter.wait()
            try:
                response = self._session.get(BASE_URL, params=query, timeout=self._timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_error = redact(str(exc), self._token)
            else:
                status = response.status_code
                if status == 200:
                    try:
                        return response.json()
                    except ValueError:
                        last_error = "response was not JSON"
                elif status == 429 or status >= 500:
                    last_error = f"HTTP {status}"
                else:
                    raise BDEError(f"HTTP {status} from the BDE API.")
            if attempt < self._max_retries:
                self._sleep(min(2.0**attempt, 30.0))
        raise BDEError(f"BDE request failed after {self._max_retries + 1} attempts: {last_error}")

    def get_series(
        self,
        code: str,
        first: str | date | None = None,
        last: str | date | None = None,
        *,
        snapshot: bool = True,
    ) -> SeriesResult:
        """Fetch one series. Dates are 'YYYY-MM-DD' strings or date objects."""
        params = {"function": "GetSeries", "timeseries": code}
        if first:
            params["firstdate"] = _fmt_date(first)
        if last:
            params["lastdate"] = _fmt_date(last)
        payload = self._request(params)
        result = parse_getseries(payload, code)
        if snapshot and self._store is not None:
            self._store.save("bde", code, payload, params=params)
        return result

    def search(self, frequency: str, *, snapshot: bool = True) -> pd.DataFrame:
        """Return the catalog of series at one frequency (DAILY, MONTHLY, QUARTERLY or ANNUAL)."""
        freq = frequency.upper()
        if freq not in FREQUENCIES:
            raise ValueError(f"frequency must be one of {FREQUENCIES}, not {frequency!r}")
        params = {"function": "SearchSeries", "frequency": freq}
        payload = self._request(params)
        frame = parse_searchseries(payload)
        frame["frequency"] = freq
        if snapshot and self._store is not None:
            self._store.save("bde-catalog", freq, payload, params=params)
        return frame
