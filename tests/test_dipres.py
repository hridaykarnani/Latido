"""Dipres's structural-balance workbook and page. Every workbook and page here is synthetic, built in the test with
the layout of the real ones (sheet BE of "Gráficos Indicador BCA 2025"); the numbers are made up."""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from chilelatido.dipres import COLUMNS, PAGE, read_workbook, workbook_links

YEARS = list(range(2001, 2026))


def synthetic_workbook(break_year: int | None = None, drop: str | None = None, sheet: str = "BE",
                       label_structural: str = "BALANCE ESTRUCTURAL") -> bytes:
    """A workbook laid out like Dipres's sheet BE, with made-up numbers. ``break_year`` makes that year's actual
    balance differ from revenue minus spending; ``drop`` leaves a row out."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(["BE Histórico Cierre Ejercicio (Medidas Comité)", None, "% sobre el PIB efectivo de cada año"])
    ws.append([None, None, "Base CC.NN. 2003"] + [None] * 9 + ["Base CC.NN. 2008"])
    ws.append([None, None] + [float(y) if y % 2 else y for y in YEARS])  # years come as numbers, some as floats
    revenue = [21 + (y % 5) * 0.4 for y in YEARS]
    cyclical = [((y % 7) - 3) * 0.5 for y in YEARS]
    spending = [22 + (y % 4) * 0.6 for y in YEARS]
    structural_revenue = [r - c for r, c in zip(revenue, cyclical)]
    actual = [r - s for r, s in zip(revenue, spending)]
    structural = [sr - s for sr, s in zip(structural_revenue, spending)]
    if break_year is not None:
        actual[YEARS.index(break_year)] += 1.0
    rows = [
        ("INGRESOS BASE DEVENGADO", revenue),
        ("AJUSTES CICLICOS A LOS INGRESOS", cyclical),
        ("      Ing. Trib. No Mineros Cíclicos", [0.1] * len(YEARS)),
        ("INGRESOS ESTRUCTURALES", structural_revenue),
        ("GASTO COMPROMETIDO", spending),
        ("BALANCE DEVENGADO", actual),
        (label_structural, structural),
    ]
    for label, values in rows:
        if label == drop:
            continue
        ws.append([label, None] + values)
    ws.append([None, "Ajuste cíclico no cobre"] + [0.2] * len(YEARS))  # a later block, labels in column B
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_read_workbook_gives_every_year_and_column():
    frame = read_workbook(synthetic_workbook())
    assert list(frame.columns) == COLUMNS
    assert list(frame.index) == YEARS
    row = frame.loc[2025]
    assert row["actual"] == pytest.approx(row["revenue"] - row["spending"])
    assert row["structural"] == pytest.approx(row["structural_revenue"] - row["spending"])


def test_labels_match_without_accents_or_extra_spaces():
    frame = read_workbook(synthetic_workbook(label_structural="  Balance   Estructural "))
    assert frame["structural"].notna().all()


def test_refuses_balances_that_do_not_add_up():
    with pytest.raises(ValueError, match="2019"):
        read_workbook(synthetic_workbook(break_year=2019))


def test_refuses_a_missing_row_or_sheet():
    with pytest.raises(ValueError, match="GASTO COMPROMETIDO"):
        read_workbook(synthetic_workbook(drop="GASTO COMPROMETIDO"))
    with pytest.raises(ValueError, match="no sheet"):
        read_workbook(synthetic_workbook(sheet="Hoja1"))


def test_workbook_links_reads_titles_newest_first():
    html = """<html><body><ul>
      <li><a href="articles-373516_doc_xls.xlsx">Gráficos Indicador BCA 2024</a></li>
      <li><a href="articles-413371_doc_xls.xlsx">Cuadros del Indicador BCA 2025</a></li>
      <li>Graficos Indicador BCA 2025 <a href="/598/articles-413372_doc_xls.xlsx"><img alt=""></a></li>
      <li><a href="articles-413370_doc_pdf.pdf">Gráficos Indicador BCA 2025 (pdf)</a></li>
    </ul></body></html>"""
    links = workbook_links(html)
    assert links == [(2025, "https://www.dipres.gob.cl/598/articles-413372_doc_xls.xlsx"),
                     (2024, "https://www.dipres.gob.cl/598/articles-373516_doc_xls.xlsx")]
    assert PAGE.startswith("https://www.dipres.gob.cl/")


def test_a_titled_link_does_not_borrow_its_neighbors_title():
    html = """<div><a href="articles-413371_doc_xls.xlsx">Cuadros del Indicador BCA 2025</a>
      <a href="articles-413372_doc_xls.xlsx">Gráficos Indicador BCA 2025</a></div>"""
    assert workbook_links(html) == [(2025, "https://www.dipres.gob.cl/598/articles-413372_doc_xls.xlsx")]


def test_workbook_links_finds_nothing_on_an_unrelated_page():
    assert workbook_links("<html><body><a href='x.xlsx'>Ejecución presupuestaria</a></body></html>") == []
