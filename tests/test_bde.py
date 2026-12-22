"""Offline tests for the BDE client. They never touch the network."""

import json
import math
from pathlib import Path

import pandas as pd
import pytest
import requests

from chilelatido import bde
from chilelatido.vintage import VintageStore

FIXTURES = Path(__file__).parent / "fixtures"
TOKEN = "tok-SECRET-123"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


class FakeSession:
    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def instant_limiter() -> bde.RateLimiter:
    return bde.RateLimiter(rate=1000, clock=lambda: 0.0, sleep=lambda seconds: None)


def make_client(session: FakeSession, **kwargs) -> bde.BDEClient:
    kwargs.setdefault("sleep", lambda seconds: None)
    return bde.BDEClient(TOKEN, session=session, limiter=instant_limiter(), **kwargs)


def test_parse_getseries_dates_values_and_status():
    result = bde.parse_getseries(load("getseries_synthetic.json"), "TEST.SERIES.D")
    assert result.code == "TEST.SERIES.D"
    assert list(result.data.index.strftime("%Y-%m-%d")) == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert result.data.iloc[0] == 900.5
    assert math.isnan(result.data.iloc[1])
    assert result.status.iloc[1] == "ND"
    assert result.data.index.name == "date"


def test_parse_searchseries_parses_day_first_dates():
    frame = bde.parse_searchseries(load("searchseries_synthetic.json"))
    assert frame.loc[0, "lastObservation"] == pd.Timestamp("2026-10-01")
    assert frame.loc[0, "seriesId"] == "TEST.A.M"


@pytest.mark.parametrize(
    "codigo, error",
    [
        (-5, bde.InvalidCredentials),
        (-50, bde.SeriesNotFound),
        (-1, bde.InvalidRequest),
        (-99, bde.BDEError),
    ],
)
def test_negative_codes_raise(codigo, error):
    with pytest.raises(error):
        bde.check_response({"Codigo": codigo, "Descripcion": "x"}, "X")


def test_zero_code_is_success():
    bde.check_response({"Codigo": 0, "Descripcion": "Success"})


def test_redact_removes_token():
    message = f"Max retries exceeded with url: /SieteRestWS.ashx?token={TOKEN}&function=GetSeries"
    cleaned = bde.redact(message, TOKEN)
    assert TOKEN not in cleaned
    assert "token=***" in cleaned
    assert "token=***" in bde.redact("...?token=abc123&x=1")


def test_rate_limiter_spaces_requests():
    now = [0.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    limiter = bde.RateLimiter(rate=4, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.wait()
    assert slept == pytest.approx([0.25, 0.25])


def test_client_sends_token_and_snapshots_without_it(tmp_path):
    session = FakeSession([FakeResponse(200, load("getseries_synthetic.json"))])
    store = VintageStore(tmp_path)
    client = make_client(session, store=store)
    result = client.get_series("TEST.SERIES.D", "2026-12-01", "2026-12-03")
    assert result.data.notna().sum() == 2
    url, params = session.calls[0]
    assert url == bde.BASE_URL
    assert params["token"] == TOKEN
    assert params["firstdate"] == "2026-12-01"
    [path] = store.paths("bde", "TEST.SERIES.D")
    record = store.load(path)
    assert "token" not in record["params"]
    assert TOKEN not in json.dumps(record)


def test_client_retries_server_errors():
    session = FakeSession([FakeResponse(503), FakeResponse(200, load("getseries_synthetic.json"))])
    slept: list[float] = []
    client = make_client(session, sleep=slept.append)
    client.get_series("TEST.SERIES.D", snapshot=False)
    assert len(session.calls) == 2
    assert slept == [1.0]


def test_client_does_not_retry_client_errors():
    session = FakeSession([FakeResponse(403)])
    client = make_client(session)
    with pytest.raises(bde.BDEError):
        client.get_series("X", snapshot=False)
    assert len(session.calls) == 1


def test_connection_errors_never_leak_the_token():
    error = requests.ConnectionError(f"failed: /SieteRestWS.ashx?token={TOKEN}&function=GetSeries")
    session = FakeSession([error, error])
    client = make_client(session, max_retries=1)
    with pytest.raises(bde.BDEError) as info:
        client.get_series("X")
    assert TOKEN not in str(info.value)
    assert info.value.__cause__ is None


def test_api_credential_error_is_raised():
    payload = {"Codigo": -5, "Descripcion": "Invalid username or password", "Series": {}, "SeriesInfos": []}
    client = make_client(FakeSession([FakeResponse(200, payload)]))
    with pytest.raises(bde.InvalidCredentials):
        client.get_series("X", snapshot=False)


def test_missing_token(monkeypatch):
    for name in bde.TOKEN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(bde.InvalidCredentials):
        bde.BDEClient()


def test_repr_hides_token():
    assert TOKEN not in repr(make_client(FakeSession([])))


def test_dates_must_be_iso():
    with pytest.raises(ValueError):
        bde._fmt_date("01-12-2026")


def test_search_rejects_unknown_frequency():
    with pytest.raises(ValueError):
        make_client(FakeSession([])).search("WEEKLY")


def test_search_tags_frequency(tmp_path):
    session = FakeSession([FakeResponse(200, load("searchseries_synthetic.json"))])
    client = make_client(session, store=VintageStore(tmp_path))
    frame = client.search("monthly")
    assert frame.loc[0, "frequency"] == "MONTHLY"
    assert session.calls[0][1]["frequency"] == "MONTHLY"
