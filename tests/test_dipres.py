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


# ---------------------------------------------------------------- the quarterly public finance report (IFP)

from chilelatido.dipres import (debt_projections, ifp_workbooks, latest_projections, read_ifp)  # noqa: E402


def annex_sheet(ws, year: int, actual: float, cyclical: float, projection: bool = True, error: float = 0.0):
    """Laid out like the IFP's annex table A.I.4 (made-up numbers); ``error`` makes the structural balance differ from
    the actual balance minus the cyclical adjustment."""
    ws.append([f"Cuadro A.I.{year - 2022}"])
    ws.append([f"Balance cíclicamente ajustado del Gobierno Central total {year}" + (" (p)" if projection else "")])
    ws.append([f"(millones de pesos {year} y % del PIB)"])
    ws.append([])
    ws.append([None, f"MM${year}", "% del PIB"])
    ws.append(["(1) Balance efectivo", actual * 3.6e6, actual])
    ws.append(["(2) Ajuste cíclico", cyclical * 3.6e6, cyclical])
    ws.append(["(2.1) Ingresos tributarios no mineros", -1.0e6, -0.3])
    ws.append(["(3)= (1-2) Balance cíclicamente ajustado", (actual - cyclical) * 3.6e6, actual - cyclical + error])
    ws.append(["(7) = (3-4+5) Balance primario cíclicamente ajustado", -4.0e6, -1.1])
    ws.append(["(p) Proyección."])


def synthetic_ifp(break_2026: bool = False) -> bytes:
    """A made-up "Cuadros Consolidados" workbook of an IFP 3T26: two annex balance tables and the debt table."""
    wb = Workbook()
    index = wb.active
    index.title = "Índice"
    index.append(["Índice"])
    index.append(["Cuadro I.4.2", "Balance del Gobierno Central total 2026 (p)"])
    annex_sheet(wb.create_sheet("C A.I.4"), 2026, -1.8, 0.5, error=1.0 if break_2026 else 0.0)
    annex_sheet(wb.create_sheet("C A.I.8"), 2027, -1.75, 0.05)
    debt = wb.create_sheet("C III.9.1")
    for row in (["Cuadro III.9.1"], ["Stock de deuda bruta 2026-2030 (p)"],
                ["Descomposición diferencias IFP 3T26 – 2T26"], ["(% del PIB)"], [],
                [None, 2026, 2027, 2028, 2029, 2030], ["IFP 2T26", 42.6, 43.5, 44.5, 45.2, 45.4],
                ["Valorización(1)", 0.1, -0.1, 0.0, 0.0, 0.0], ["IFP 3T26", 42.7, 42.5, 43.5, 44.0, 43.9],
                ["(p) Proyección."]):
        debt.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_read_ifp_takes_the_annex_balances_and_the_debt_path():
    rows = read_ifp(synthetic_ifp(), "https://www.dipres.gob.cl/598/articles-433299_Version_Excel.xlsx")
    assert set(rows["report"]) == {"IFP 3T26"}
    get = lambda year, measure: rows[(rows.year == year) & (rows.measure == measure)]["value"].iloc[0]  # noqa: E731
    assert get(2026, "structural") == pytest.approx(-2.3) and get(2026, "actual") == pytest.approx(-1.8)
    assert get(2027, "structural") == pytest.approx(-1.8)
    assert get(2030, "gross_debt") == pytest.approx(43.9)  # the report's own row, not the one before
    assert set(rows[rows.measure == "structural"]["kind"]) == {"projection"}


def test_kind_of_figure_by_report_and_year():
    from chilelatido.dipres import kind

    assert kind("IFP 4T25", 2025) == "preliminary" and kind("IFP 4T25", 2026) == "projection"
    assert kind("IFP 1T26", 2025) == "close" and kind("IFP 3T26", 2027) == "projection"


def test_read_ifp_refuses_balances_that_do_not_add_up():
    with pytest.raises(ValueError, match="do not add up"):
        read_ifp(synthetic_ifp(break_2026=True))


def test_ifp_workbooks_are_the_cuadros_consolidados_newest_first():
    html = """<div>
      <a href="articles-433299_Informe_PDF.pdf?ts=1">Informe de Finanzas Públicas Tercer Trimestre</a>
      <a href="articles-433299_Version_Excel.xlsx?ts=2">Cuadros Consolidados Informe de Finanzas Públicas Tercer Tri</a>
      <a href="articles-433299_version_excel_graficos.xlsx?ts=3">Compilado de gráficos Informe Tercer Trimestre</a>
      <a href="articles-404483_Version_Excel_cuadros.xlsx?ts=4">Cuadros Consolidados Informe Cuarto Trimestre</a>
    </div>"""
    assert ifp_workbooks(html) == [
        (433299, "https://www.dipres.gob.cl/598/articles-433299_Version_Excel.xlsx?ts=2"),
        (404483, "https://www.dipres.gob.cl/598/articles-404483_Version_Excel_cuadros.xlsx?ts=4")]


def test_latest_projections_compare_reports_by_year_then_quarter():
    import pandas as pd

    table = pd.DataFrame({"report": ["IFP 4T25", "IFP 1T26", "IFP 3T25"], "year": [2026] * 3,
                          "measure": ["structural"] * 3, "value": [-2.7, -2.6, -2.2], "kind": ["projection"] * 3,
                          "url": ["a", "b", "c"]})
    report, rows = latest_projections(table)
    assert report == "IFP 1T26" and list(rows["value"]) == [-2.6]
    assert latest_projections(table.iloc[0:0]) == (None, None)


def test_debt_projections_ignore_other_tables():
    import pandas as pd

    assert debt_projections(pd.DataFrame([["Cuadro I.1.1"], ["Supuestos macroeconómicos 2026 (p)"]])) is None
