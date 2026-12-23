"""Offline tests for the Dirección del Trabajo's reports on termination notices (chilelatido.dt). The Cuadro 1 page is
an excerpt of the August 2026 report (tests/fixtures/dt); the listing pages below are synthetic, made up for the tests
in the two title styles the DT has used."""

from pathlib import Path

import pandas as pd
import pytest

from chilelatido import dt

FIXTURE = Path(__file__).parent / "fixtures" / "dt" / "cuadro1_august_2026_excerpt.txt"
CONTENTS = ("Contenido\n   Cuadro 1: Número total de trabajadores involucrados en cartas totales, por causal art. 161 inciso 1 "
            "y variación interanual de ambas. Desde 01 septiembre 2025 al 31 agosto 2026. ......... 7\n")


def test_cuadro_1_is_read_month_by_month():
    frame = dt.parse_summary([CONTENTS, FIXTURE.read_text(encoding="utf-8")])
    assert list(frame.index) == list(pd.date_range("2025-09-01", "2026-08-01", freq="MS"))
    # November 2025: 38,144 notices for the firm's needs, 5.0% more than a year earlier, as the press reported.
    nov = frame.loc["2025-11-01"]
    assert (nov["total"], nov["art161"], nov["total_yoy"], nov["art161_yoy"]) == (199381, 38144, 4.9, 5.0)
    assert frame.loc["2026-08-01", "art161"] == 38147 and frame.loc["2026-01-01", "art161_yoy"] == -15.9


def test_rows_out_of_order_or_missing_are_refused():
    text = FIXTURE.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        dt.parse_summary([text.replace("Octubre", "Noviembre", 1)])
    with pytest.raises(ValueError):
        dt.parse_summary(["\n".join(line for line in text.splitlines() if "Agosto" not in line)])
    with pytest.raises(ValueError):
        dt.parse_summary([CONTENTS])  # the contents page names Cuadro 1 but holds no rows
    with pytest.raises(ValueError):
        dt.parse_summary([text.replace("38.144", "238.144")])  # more art. 161 notices than notices in all


def test_listing_gives_each_report_month_its_pdf():
    html = """
    <div class="item"><a href="articles-130072_archivo_01.pdf"><img src="x.jpg"></a>
      <span>Cartas de aviso de término de contrato - Septiembre 2026</span><span>pdf 1368.5kb</span></div>
    <div class="item"><a href="articles-129903_archivo_01.pdf"
      title="Ir a Cartas de aviso de término de contrato - Agosto 2026">Cartas de aviso de término de contrato -
      Agosto 2026</a></div>
    <div class="item"><a href="articles-129217_archivo_01.pdf"
      title="Ir a Informe Mensual de Terminaciones de Contrato de Trabajo - Febrero 2026">pdf</a></div>
    <ul><li><a href="articles-1_archivo_01.pdf"></a></li><li>Cartas de aviso de término de contrato - Mayo 2026</li>
      <li>Cartas de aviso de término de contrato - Junio 2026</li></ul>
    """
    found = dt.report_pdfs(html, "https://dt.gob.cl/portal/1629/w3-propertyvalue-188840.html")
    assert found == {
        pd.Timestamp("2026-02-01"): "https://dt.gob.cl/portal/1629/articles-129217_archivo_01.pdf",
        pd.Timestamp("2026-08-01"): "https://dt.gob.cl/portal/1629/articles-129903_archivo_01.pdf",
        pd.Timestamp("2026-09-01"): "https://dt.gob.cl/portal/1629/articles-130072_archivo_01.pdf",
    }  # the link inside a list that names two reports is left out


def test_newer_reports_win():
    old = pd.DataFrame({"total": [100_000.0, 110_000.0], "art161": [20_000.0, 21_000.0], "total_yoy": [1.0, 2.0],
                        "art161_yoy": [3.0, 4.0]}, index=pd.to_datetime(["2025-07-01", "2025-08-01"]))
    new = old.loc[["2025-08-01"]].assign(art161=21_500.0)
    merged = dt.merge({pd.Timestamp("2025-08-01"): old, pd.Timestamp("2025-09-01"): new})
    assert merged.loc["2025-08-01", "art161"] == 21_500 and merged.loc["2025-08-01", "report"] == "2025-09-01"
    assert merged.loc["2025-07-01", "report"] == "2025-08-01"


def test_the_pull_reads_the_newest_report_and_one_every_three_months_back():
    import importlib.util

    spec = importlib.util.spec_from_file_location("pull_dt", Path(__file__).parents[1] / "scripts" / "pull_dt.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    months = list(pd.date_range("2024-01-01", "2026-09-01", freq="MS").drop(pd.Timestamp("2025-03-01")))
    assert module.wanted(months, 2) == [pd.Timestamp(m) for m in (
        "2026-09-01", "2026-06-01", "2026-03-01", "2025-12-01", "2025-09-01", "2025-06-01", "2024-12-01",
        "2024-09-01")]  # March 2025 is not listed
