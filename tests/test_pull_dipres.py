"""Offline tests for scripts/pull_dipres.py: it takes the newest workbook the page links, falls back when a workbook
is unusable, and never replaces the file with an older year. Pages and workbooks are synthetic; fetch is a fake."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

from chilelatido.web import Fetched
from chilelatido.dipres import IFP_PAGE
from test_dipres import synthetic_ifp, synthetic_workbook

ROOT = Path(__file__).resolve().parents[1]
PAGE_HTML = b"""<html><body>
<a href="articles-1_doc_xls.xlsx">Graficos Indicador BCA 2024</a>
<a href="articles-2_doc_xls.xlsx">Graficos Indicador BCA 2025</a>
</body></html>"""
NEW = "https://www.dipres.gob.cl/598/articles-2_doc_xls.xlsx"
OLD = "https://www.dipres.gob.cl/598/articles-1_doc_xls.xlsx"


def load_script(tmp_path, monkeypatch, answers: dict):
    spec = importlib.util.spec_from_file_location("pull_dipres", ROOT / "scripts" / "pull_dipres.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def fake_fetch(url, store, session=None, timeout=90, form=None):
        calls.append(url)
        content = answers.get(url)
        return Fetched(url, 200 if content is not None else 404, "", content or b"")

    monkeypatch.setattr(module, "fetch", fake_fetch)
    monkeypatch.setattr(module, "OUT", tmp_path / "structural.csv")
    monkeypatch.setattr(module, "STATE", tmp_path / "source.json")
    monkeypatch.setattr(module, "PROJECTIONS", tmp_path / "projections.csv")
    monkeypatch.setattr(module, "FALLBACK", {2023: "https://www.dipres.gob.cl/598/articles-0_doc_xls.xlsx"})
    return module, calls


def test_takes_the_newest_linked_workbook(tmp_path, monkeypatch):
    module, calls = load_script(tmp_path, monkeypatch, {module_page(): PAGE_HTML, NEW: synthetic_workbook(),
                                                        OLD: synthetic_workbook()})
    assert module.main([]) == 0
    assert calls == [IFP_PAGE, module_page(), NEW]
    frame = pd.read_csv(tmp_path / "structural.csv").set_index("year")
    assert frame.index[0] == 2001 and frame.index[-1] == 2025
    state = json.loads((tmp_path / "source.json").read_text())
    assert state["url"] == NEW and state["last_year"] == 2025 and state["last_year_seen_at"] == ""


def test_falls_back_when_a_workbook_is_unusable(tmp_path, monkeypatch):
    module, calls = load_script(tmp_path, monkeypatch, {module_page(): PAGE_HTML, NEW: b"not a workbook",
                                                        OLD: synthetic_workbook()})
    assert module.main([]) == 0
    assert calls == [IFP_PAGE, module_page(), NEW, OLD]
    assert json.loads((tmp_path / "source.json").read_text())["url"] == OLD


def test_keeps_the_file_when_nothing_is_usable(tmp_path, monkeypatch):
    module, _ = load_script(tmp_path, monkeypatch, {module_page(): b"<html></html>"})
    (tmp_path / "structural.csv").write_text("year,structural\n2025,-3.6\n")
    assert module.main([]) == 1
    assert (tmp_path / "structural.csv").read_text() == "year,structural\n2025,-3.6\n"


def test_never_replaces_the_file_with_an_earlier_year(tmp_path, monkeypatch):
    short = synthetic_workbook()
    module, _ = load_script(tmp_path, monkeypatch, {module_page(): PAGE_HTML, NEW: short, OLD: short})
    (tmp_path / "structural.csv").write_text("year,structural\n2001,1.0\n2026,-2.0\n")
    assert module.main([]) == 1  # both workbooks end in 2025
    assert "2026" in (tmp_path / "structural.csv").read_text()


def module_page() -> str:
    from chilelatido.dipres import PAGE

    return PAGE


IFP_HTML = b"""<html><body>
<a href="articles-433299_Version_Excel.xlsx?ts=2">Cuadros Consolidados Informe de Finanzas Publicas Tercer Trimestre</a>
</body></html>"""
IFP_XLSX = "https://www.dipres.gob.cl/598/articles-433299_Version_Excel.xlsx?ts=2"


def test_reads_each_new_report_once(tmp_path, monkeypatch):
    answers = {IFP_PAGE: IFP_HTML, IFP_XLSX: synthetic_ifp(), module_page(): PAGE_HTML, NEW: synthetic_workbook()}
    module, calls = load_script(tmp_path, monkeypatch, answers)
    assert module.main([]) == 0
    assert calls[:2] == [IFP_PAGE, IFP_XLSX]
    table = pd.read_csv(tmp_path / "projections.csv")
    assert set(table["report"]) == {"IFP 3T26"} and len(table[table.measure == "structural"]) == 2
    calls.clear()
    assert module.main([]) == 0
    assert IFP_XLSX not in calls  # already read
