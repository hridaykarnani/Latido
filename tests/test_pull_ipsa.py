"""Offline tests for scripts/pull_ipsa.py: which days it asks for, holidays, the time budget and an earlier source's
file. The bulletins are synthetic (hand-made PDFs with made-up closes); the network is a fake session."""

import importlib.util
import json
from datetime import date
from pathlib import Path

import pandas as pd

from chilelatido.bolsa import bulletin_url
from chilelatido.markets import read_closes, write_closes
from test_markets import bulletin

ROOT = Path(__file__).resolve().parents[1]
WEEKDAYS = ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES"]
MONTHS = ["", "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
          "NOVIEMBRE", "DICIEMBRE"]


class FakeResponse:
    def __init__(self, status, content=b""):
        self.status_code, self.content = status, content


class FakeSession:
    def __init__(self, closes: dict):
        self.closes, self.calls = closes, []

    def get(self, url, **kwargs):
        self.calls.append(url)
        days = sorted(self.closes)
        for i, day in enumerate(days):
            if bulletin_url(day) == url:
                value = self.closes[day]
                change = (value / self.closes[days[i - 1]] - 1) * 100 if i else 0.1  # consistent with the day before
                text = f"{WEEKDAYS[day.weekday()]} {day.day:02d} DE {MONTHS[day.month]} DE {day.year}"
                number = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                printed = f"{change:.2f}".replace(".", ",")
                return FakeResponse(200, bulletin(text, f"MSCI IPSA {number} {printed} 0,20 0,30 0,40"))
        return FakeResponse(404, b"File Not Found")


def load(tmp_path, monkeypatch, closes, today):
    spec = importlib.util.spec_from_file_location("pull_ipsa", ROOT / "scripts" / "pull_ipsa.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    session = FakeSession(closes)
    monkeypatch.setattr(module.requests, "Session", lambda: session)
    monkeypatch.setattr(module, "santiago_today", lambda: today)
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    monkeypatch.setattr(module, "ROOT", tmp_path)  # no committed series here: the monthly check is skipped
    return module, session


def test_reads_the_newest_days_first_and_marks_holidays(tmp_path, monkeypatch):
    closes = {date(2026, 12, 4): 10755.75, date(2026, 12, 7): 10705.38, date(2026, 12, 9): 10831.29,
              date(2026, 12, 10): 10681.96, date(2026, 12, 11): 10700.92}
    module, session = load(tmp_path, monkeypatch, closes, today=date(2026, 12, 14))
    out = tmp_path / "ipsa_daily.csv"
    assert module.main(["--out", str(out), "--start", "2026-12-04"]) == 0
    # Today's bulletin is not out yet; the 8th (a holiday) has none.
    assert session.calls[0] == bulletin_url(date(2026, 12, 14))
    assert list(read_closes(out)) == [10755.75, 10705.38, 10831.29, 10681.96, 10700.92]
    meta = json.loads(out.with_suffix(".json").read_text())
    assert meta["source"] == "Bolsa de Santiago" and meta["no_bulletin"] == ["2026-12-08"]
    assert meta["files"]["2026-12-10"]["bytes"] > 0 and len(meta["files"]["2026-12-10"]["sha256"]) == 64
    # The next run asks only for the day still missing: today's (still not out), not the holiday.
    session.calls.clear()
    assert module.main(["--out", str(out), "--start", "2026-12-04"]) == 0
    assert session.calls == [bulletin_url(date(2026, 12, 14))]


def test_a_time_budget_leaves_the_rest_for_the_next_run(tmp_path, monkeypatch):
    closes = {d.date(): 10000.0 + i for i, d in enumerate(pd.bdate_range("2026-11-02", "2026-12-10"))}
    module, session = load(tmp_path, monkeypatch, closes, today=date(2026, 12, 10))
    out = tmp_path / "ipsa_daily.csv"
    assert module.main(["--out", str(out), "--start", "2026-11-02", "--seconds", "0"]) == 1
    # With no time at all nothing is asked and there is no file yet.
    assert session.calls == [] and not out.exists()
    assert module.main(["--out", str(out), "--start", "2026-11-02"]) == 0
    assert len(read_closes(out)) == len(closes) and json.loads(out.with_suffix(".json").read_text())["complete"]


def test_a_file_from_an_earlier_source_is_replaced(tmp_path, monkeypatch):
    out = tmp_path / "ipsa_daily.csv"
    old = pd.Series([1.0], index=pd.to_datetime(["2026-12-09"]))
    write_closes(old, out, {"source": "findic.cl"})
    module, _ = load(tmp_path, monkeypatch, {date(2026, 12, 10): 10681.96}, today=date(2026, 12, 10))
    assert module.main(["--out", str(out), "--start", "2026-12-10"]) == 0
    assert list(read_closes(out)) == [10681.96]


def test_a_provisional_close_is_corrected_and_the_printed_one_kept(tmp_path, monkeypatch):
    closes = {date(2026, 9, 11): 11220.60, date(2026, 9, 14): 11342.39, date(2026, 9, 15): 11322.60}
    module, session = load(tmp_path, monkeypatch, closes, today=date(2026, 9, 15))
    # The 14th's bulletin printed a provisional close; the 15th's change is against the official one.
    session.closes = dict(closes)
    real_get = session.get

    def provisional(url, **kwargs):
        response = real_get(url, **kwargs)
        if url == bulletin_url(date(2026, 9, 14)):
            text = "LUNES 14 DE SEPTIEMBRE DE 2026"
            response = FakeResponse(200, bulletin(text, "MSCI IPSA 11.272,10 0,46 0,46 -0,38 7,54"))
        return response

    session.get = provisional
    out = tmp_path / "ipsa_daily.csv"
    assert module.main(["--out", str(out), "--start", "2026-09-11"]) == 0
    assert read_closes(out)[pd.Timestamp("2026-09-14")] == 11341.88
    assert read_closes(out, column="printed")[pd.Timestamp("2026-09-14")] == 11272.10
    meta = json.loads(out.with_suffix(".json").read_text())
    assert meta["corrected"] == {"2026-09-14": {"printed": 11272.1, "close": 11341.88}}
