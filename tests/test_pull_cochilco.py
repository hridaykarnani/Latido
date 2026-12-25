"""Offline test of scripts/pull_cochilco.py's plan: which files it reads. Pages and texts are synthetic, made up for the
test in the layout of Cochilco's listings and PDFs."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

from chilelatido.web import Fetched
from tests.test_cochilco import MONTHLY, RUEDA

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pull_cochilco", ROOT / "scripts" / "pull_cochilco.py")
pull = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pull)

BASE = "https://www.cochilco.cl/web/download/"
MONTHLY_PAGE = f"""<a class="wpfd-file-link" href="{BASE}1/2026/1/noviembre-2026.pdf" title="Noviembre 2026">x</a>
<a class="wpfd-file-link" href="{BASE}1/2026/2/octubre-2026.pdf" title="Octubre 2026">x</a>"""
DAILY_PAGE = f"""<a class="wpfd-file-link" href="{BASE}2/diciembre-2026/3/rueda-24-12-2026.pdf" title="Rueda 24-12-2026">x</a>
<a class="wpfd-file-link" href="{BASE}2/octubre-2026/4/rueda-30-10-2026.pdf" title="Rueda 30-10-2026">x</a>
<a class="wpfd-file-link" href="{BASE}2/noviembre-2026/5/rueda-30-11-2026.pdf" title="Rueda 30-11-2026">x</a>"""
TEXTS = {
    f"{BASE}1/2026/1/noviembre-2026.pdf": MONTHLY,
    f"{BASE}1/2026/2/octubre-2026.pdf": "a summary in a layout the reader refuses",
    f"{BASE}2/diciembre-2026/3/rueda-24-12-2026.pdf": RUEDA,
    f"{BASE}2/octubre-2026/4/rueda-30-10-2026.pdf": RUEDA.replace("diciembre 24", "octubre 30"),
    f"{BASE}2/noviembre-2026/5/rueda-30-11-2026.pdf": RUEDA.replace("diciembre 24", "noviembre 30"),
}


def test_days_come_from_the_rueda_only_where_no_summary_covers_them(tmp_path, monkeypatch):
    read = []

    def fake_fetch(url, store, session=None, **kwargs):
        html = MONTHLY_PAGE if "mensual" in url else DAILY_PAGE
        return Fetched(url, 200, "text/html", html.encode())

    def fake_read_pdf(url, store, session):
        read.append(url)
        return TEXTS[url], {"bytes": 1, "sha256": "x", "created": "2026-12-24T10:17:44-03:00", "read": "now"}

    monkeypatch.setattr(pull, "fetch", fake_fetch)
    monkeypatch.setattr(pull, "read_pdf", fake_read_pdf)
    assert pull.main(["--root", str(tmp_path), "--since", "2026-10", "--pause", "0"]) == 0
    # November's summary covers November 30, so that day's Rueda is not read. October's summary is refused, so
    # October 30 comes from its Rueda. December has no summary yet.
    assert f"{BASE}2/noviembre-2026/5/rueda-30-11-2026.pdf" not in read
    assert f"{BASE}2/octubre-2026/4/rueda-30-10-2026.pdf" in read
    frame = pd.read_csv(tmp_path / "cochilco" / "copper.csv", parse_dates=["date"]).set_index("date")
    assert frame.loc["2026-11-30", "kind"] == "mensual"
    assert frame.loc["2026-10-30", "kind"] == "diaria" and frame.loc["2026-12-24", "kind"] == "diaria"
    source = json.loads((tmp_path / "cochilco" / "source.json").read_text())
    assert source["files"][f"{BASE}1/2026/2/octubre-2026.pdf"]["ok"] is False
    # A second run reads nothing new: the refused summary waits for a new FORMAT of the readers.
    read.clear()
    assert pull.main(["--root", str(tmp_path), "--since", "2026-10", "--pause", "0"]) == 0
    assert read == []
