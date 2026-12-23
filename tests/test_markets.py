"""Offline tests for the Yahoo Finance reader (chilelatido.markets). The payloads are synthetic."""

import pandas as pd

from chilelatido import site
from chilelatido.markets import merge_closes, parse_chart, read_closes, write_closes


def synthetic_payload(closes, start="2026-12-14", end_epoch=None):
    days = pd.bdate_range(start, periods=len(closes))
    # Yahoo stamps daily bars at the session's open, 09:30 in Santiago (12:30 UTC in summer).
    stamps = [int((day + pd.Timedelta(hours=12, minutes=30)).tz_localize("UTC").timestamp()) for day in days]
    meta = {"symbol": "^IPSA", "currency": "CLP", "exchangeName": "SGO", "exchangeTimezoneName": "America/Santiago",
            "currentTradingPeriod": {"regular": {"start": stamps[-1], "end": end_epoch or stamps[-1] + 6 * 3600}}}
    return {"chart": {"result": [{"meta": meta, "timestamp": stamps,
                                  "indicators": {"quote": [{"close": closes}]}}], "error": None}}


def test_parse_chart_dates_closes_in_santiago_and_drops_an_open_session():
    payload = synthetic_payload([11000.5, None, 11100.0, 11150.25])
    last_stamp = payload["chart"]["result"][0]["timestamp"][-1]
    closed, meta = parse_chart(payload, now=last_stamp + 7 * 3600)  # after the close
    assert list(closed.index.strftime("%Y-%m-%d")) == ["2026-12-14", "2026-12-16", "2026-12-17"]
    assert closed.iloc[-1] == 11150.25 and meta["exchangeName"] == "SGO"
    open_session, _ = parse_chart(payload, now=last_stamp + 3600)  # the market is still open
    assert open_session.index[-1] == pd.Timestamp("2026-12-16")


def test_merge_keeps_old_days_and_takes_new_values(tmp_path):
    old = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"]))
    new = pd.Series([3.5, 4.0], index=pd.to_datetime(["2026-12-03", "2026-12-04"]))
    merged = merge_closes(old, new)
    assert list(merged) == [1.0, 2.0, 3.5, 4.0]
    write_closes(merged, tmp_path / "ipsa_daily.csv", {"symbol": "^IPSA"})
    assert list(read_closes(tmp_path / "ipsa_daily.csv")) == [1.0, 2.0, 3.5, 4.0]
    assert (tmp_path / "ipsa_daily.json").exists()


def test_site_uses_daily_closes_when_present(tmp_path):
    days = pd.bdate_range("2025-01-02", "2026-12-21")
    closes = pd.Series([8000 + i for i in range(len(days))], index=days, dtype=float)
    write_closes(closes, tmp_path / "data" / "licensed" / "ipsa_daily.csv", {"symbol": "^IPSA"})
    from datetime import datetime, timezone

    site.build(tmp_path / "data" / "series", tmp_path / "out", now=datetime(2026, 12, 22, tzinfo=timezone.utc),
               calendar_path=tmp_path / "none.csv")
    home = (tmp_path / "out" / "index.html").read_text()
    spanish = home.split('<div class="lang-version" lang="en" hidden>')[0]
    assert "Bolsa de Santiago vía Yahoo" in spanish and "21 dic" in spanish
    markets = (tmp_path / "out" / "mercados" / "index.html").read_text()
    assert "cierre diario" in markets and "no se republica" in markets
