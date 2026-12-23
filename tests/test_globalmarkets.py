"""Offline tests for the world market readers. Every file and answer below is synthetic, made up for the tests."""

import json
from datetime import date

import pandas as pd
import pytest

from chilelatido import globalmarkets as gm


def test_vix_history_is_read_by_day():
    text = "DATE,OPEN,HIGH,LOW,CLOSE\n01/02/1990,17.24,17.24,17.24,17.24\n12/22/2026,14.10,15.00,13.90,14.52\n"
    s = gm.parse_vix(text)
    assert s.index[0] == pd.Timestamp("1990-01-02") and s.iloc[-1] == pytest.approx(14.52)


def test_vix_refuses_a_file_with_impossible_values():
    with pytest.raises(ValueError):
        gm.parse_vix("DATE,OPEN,HIGH,LOW,CLOSE\n12/22/2026,1,1,1,1452\n")


def test_fred_csv_skips_days_without_a_value_in_both_header_styles():
    new = "observation_date,DGS10\n2026-12-18,4.12\n2026-12-21,.\n2026-12-22,4.18\n"
    old = "DATE,DGS10\n2026-12-18,4.12\n2026-12-21,\n2026-12-22,4.18\n"
    for text in (new, old):
        s = gm.parse_fred(text, "us_10y")
        assert list(s.index.strftime("%Y-%m-%d")) == ["2026-12-18", "2026-12-22"] and s.iloc[-1] == 4.18


def test_coinbase_candles_give_each_days_close():
    rows = [[1766448000, 90.0, 110.0, 95.0, 101.5, 7.0], [1766361600, 80.0, 100.0, 85.0, 95.0, 6.0]]  # newest first
    s = gm.parse_candles(json.dumps(rows))
    assert list(s.index.strftime("%Y-%m-%d")) == ["2025-12-22", "2025-12-23"] and s.iloc[-1] == 101.5


def test_candle_windows_cover_the_range_in_pages_coinbase_accepts():
    windows = gm.candle_windows(date(2025, 1, 1), date(2026, 12, 23))
    assert windows[0][1] == date(2026, 12, 23) and windows[-1][0] == date(2025, 1, 1)
    assert all((right - left).days + 1 <= 300 for left, right in windows)
    days = sum((right - left).days + 1 for left, right in windows)
    assert days == (date(2026, 12, 23) - date(2025, 1, 1)).days + 1  # no gaps, no overlaps
    assert gm.coinbase_url(date(2026, 12, 1), date(2026, 12, 23)).endswith("start=2026-12-01T00:00:00Z&end=2026-12-24T00:00:00Z")


def test_todays_candle_is_left_out_until_the_day_ends():
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-12-22", "2026-12-23"]))
    assert list(gm.completed_days(s, date(2026, 12, 23))) == [1.0]


def test_change_over_a_period_uses_the_last_value_before_it():
    s = pd.Series([100.0, 110.0, 121.0], index=pd.to_datetime(["2025-12-19", "2026-11-20", "2026-12-22"]))
    assert gm.changes(s, s.index[-1], 365) == pytest.approx(21.0)
    assert gm.changes(s, s.index[-1], 30) == pytest.approx(10.0)


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self.content = status, body.encode() if isinstance(body, str) else body
        self.text = self.content.decode()


class FakeSession:
    """Answers Coinbase's candle requests with one synthetic candle per day of the window asked for."""

    def __init__(self):
        self.urls = []

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        start = pd.Timestamp(url.split("start=")[1][:10])
        end = pd.Timestamp(url.split("end=")[1][:10])
        days = pd.date_range(start, end - pd.Timedelta(days=1))
        rows = [[int(d.timestamp()), 1.0, 2.0, 1.0, 1000.0 + d.dayofyear, 1.0] for d in reversed(days)]
        return FakeResponse(200, json.dumps(rows))


def test_bitcoin_reads_the_whole_history_then_only_the_last_days(tmp_path, monkeypatch):
    import scripts.pull_global as pull

    monkeypatch.setattr(gm, "BITCOIN_START", date(2026, 1, 1))
    monkeypatch.setattr(pull, "BITCOIN_START", date(2026, 1, 1))
    monkeypatch.setattr(pull, "utc_today", lambda: date(2026, 12, 23))
    session = FakeSession()
    print(pull.pull_bitcoin(session, tmp_path, pause=0))
    first = len(session.urls)
    s = pd.read_csv(tmp_path / "licensed" / "bitcoin_daily.csv", parse_dates=["date"]).set_index("date")["close"]
    assert first == 2 and s.index[0] == pd.Timestamp("2026-01-01") and s.index[-1] == pd.Timestamp("2026-12-22")
    assert json.loads((tmp_path / "licensed" / "bitcoin_daily.json").read_text())["source"] == "Coinbase"
    pull.pull_bitcoin(session, tmp_path, pause=0)
    assert len(session.urls) == first + 1  # the second run asks for the last few days only
