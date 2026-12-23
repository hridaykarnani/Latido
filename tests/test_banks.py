"""Offline tests for the CMF's bank delinquency workbooks (chilelatido.banks). The workbook and the listing below are
synthetic, made up for the tests in the layout of the CMF's "Mora 90 Indiv" sheet and its listing page."""

import io

import openpyxl
import pandas as pd
import pytest

from chilelatido import banks


def workbook(month="OCTUBRE", year=2026, system=(2.4752, 2.4752, 2.3884, 2.6144, 2.4296, 2.6604), title=True):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Mora 90 Indiv"
    sheet.append([None, None, "(85700.00.00+ 85800.00.00+ 85900.00.00) / 50000.00.00"])
    sheet.append([None, "← Presione [+] para ver códigos de cuentas."])
    sheet.append([None, "INDICADORES DE RIESGO DE CRÉDITO CARTERA CON MOROSIDAD 90 DÍAS O MÁS (INDIVIDUAL) AL MES DE "
                        f"{month} DE {year}" if title else "INDICADORES DE RIESGO DE CRÉDITO"])
    sheet.append([None, "(Cifras en porcentajes de su respectiva cartera)"])
    sheet.append([])
    sheet.append([])
    sheet.append([None, "Instituciones (*)", "Cartera con morosidad de 90 días o más (1) (%)", None, None, None, None,
                  None, None, None, "Cartera con morosidad de 90 días o más (MM$)"])
    sheet.append([None, None, "Colocaciones (costo amortizado y valor razonable)", "Colocaciones a costo amortizado",
                  None, None, None, None, None, None, "Colocaciones (costo amortizado y valor razonable)"])
    sheet.append([None, None, None, "Total", "Comerciales", "Personas", None, None, "Adeudado por bancos"])
    sheet.append([None, None, None, None, None, "Total", "Consumo", "Vivienda"])
    sheet.append([])
    sheet.append([])
    sheet.append([None, "Banco Uno", 1.4, 1.4, 1.5, 1.0, 1.4, 0.9, "---", None, 238435.1])
    sheet.append([])
    sheet.append([None, "Sistema Bancario", system[0], system[0], system[2], system[3], system[4], system[5], 0, None,
                  6296722.4])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_the_system_row_is_read_by_its_headers():
    month, values = banks.read_workbook(workbook())
    assert month == pd.Timestamp("2026-10-01")
    assert values == pytest.approx({"total": 2.4752, "commercial": 2.3884, "persons": 2.6144, "consumer": 2.4296,
                                    "housing": 2.6604})


def test_bad_workbooks_are_refused():
    with pytest.raises(ValueError):
        banks.read_workbook(workbook(title=False))
    with pytest.raises(ValueError):  # persons outside the consumer and housing shares it averages
        banks.read_workbook(workbook(system=(2.5, 2.5, 2.4, 3.5, 2.4, 2.7)))
    with pytest.raises(ValueError):
        banks.read_workbook(workbook(system=(42.0, 42.0, 2.4, 2.6, 2.4, 2.7)))


def test_listing_links_resolve_against_the_base_href():
    html = """<html><head><base href="/portal/estadisticas/626/w4-propertyvalue-28914.html"/></head><body>
    <a href="articles-115278_recurso_1.xlsx?ts=1796041214" aria-label="Descargar Octubre 2026 (xlsx, se abre en nueva
      ventana)"><span></span></a>
    <a href="articles-114571_recurso_1.xlsx?ts=1793359549" aria-label="Descargar Septiembre 2026 (xlsx)"></a>
    <a href="articles-1_recurso_1.xlsx"></a></body></html>"""
    assert banks.workbook_links(html, banks.LISTING) == {
        pd.Timestamp("2026-09-01"): "https://www.cmfchile.cl/portal/estadisticas/626/articles-114571_recurso_1.xlsx"
                                    "?ts=1793359549",
        pd.Timestamp("2026-10-01"): "https://www.cmfchile.cl/portal/estadisticas/626/articles-115278_recurso_1.xlsx"
                                    "?ts=1796041214",
    }


def test_an_older_layout_without_the_persons_sub_columns_is_refused():
    book = openpyxl.load_workbook(io.BytesIO(workbook()))
    sheet = book.active
    for row in sheet.iter_rows():
        for cell in row:
            if cell.value in ("Comerciales", "Personas", "Consumo", "Vivienda", "Total"):
                cell.value = None
    sheet["F9"] = "Personas, Consumo y Vivienda"  # one header where the older files had them together
    sheet["E9"] = "Comerciales"
    out = io.BytesIO()
    book.save(out)
    with pytest.raises(ValueError):
        banks.read_workbook(out.getvalue())
