"""The CNE's retail fuel price workbook (chilelatido.cne). The workbook and page here are synthetic, laid out like the
CNE's (precios_comb_liquidos_en_el_pais-2026-12-07.xlsx, inspected on December 24, 2026)."""

import io
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from chilelatido.cne import national, read_sheet, read_workbook, workbook_link

CITIES = [" METROPOLITANA", "ARICA", "IQUIQUE", "ANTOFAGASTA", " COPIAPÓ", "LA SERENA", "VALPARAÍSO", "RANCAGUA", "TALCA",
          "CHILLÁN", " CONCEPCIÓN", "TEMUCO", "VALDIVIA", " PUERTO MONTT", " COYHAIQUE", " PUNTA ARENAS"]


def sheet_rows(fuel_label: str, rows: list[tuple], extra_header_row: bool = False) -> list[list]:
    head = [
        [None, None, "PRECIOS OBSERVADOS A PÚBLICO: PROMEDIOS NOMINALES EN REGIONES Y REGIÓN METROPOLITANA ($/LITRO)"],
        [None, "FUENTE HASTA DICIEMBRE 2012: ENCUESTA DE PRECIOS SERNAC"],
        [None, "ND:  NO DISPONIBLE"],
        [None, "NE:  NO EXISTE"],
        [None, None, 13, 15, 1, 2, 3, 4, 5, 6, 7, 16, 8, 9, 14, 10, 11, 12],
        [None, fuel_label.split()[0], None, None, None, None, None, None, " REGIONES"],
        [None, fuel_label, "REGIÓN"] + ["X REGIÓN"] * 15,
    ]
    if extra_header_row:  # the gasoline 93 sheet has one more row before "Fecha"
        head.append([])
    head.append([None, "Fecha"] + CITIES)
    return head + [[None, when, *values] for when, values in rows]


def workbook(sheets: dict[str, list[list]]) -> bytes:
    import openpyxl

    book = openpyxl.Workbook()
    book.active.title = "Hoja1"
    for name, rows in sheets.items():
        ws = book.create_sheet(name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def prices(base: float) -> list:
    return [base + 10 * k for k in range(16)]


def test_the_newest_workbook_is_found_on_the_page():
    html = ('<a href="https://www.cne.cl/wp-content/uploads/2026/11/precios_comb_liquidos_en_el_pais-2026-11-09.xlsx">x</a>'
            '<a href="/wp-content/uploads/2026/12/precios_comb_liquidos_en_el_pais-2026-12-07.xlsx">y</a>'
            '<a href="/wp-content/uploads/2026/12/precios_paridad.xlsx">z</a>')
    url, when = workbook_link(html)
    assert url == "https://www.cne.cl/wp-content/uploads/2026/12/precios_comb_liquidos_en_el_pais-2026-12-07.xlsx"
    assert when == pd.Timestamp("2026-12-07")
    assert workbook_link("<p>nothing</p>") is None


def test_a_sheet_reads_by_month_and_region():
    rows = sheet_rows("93 S/P", [(datetime(1994, 1, 1), [166.5, None] + prices(179)[2:]),
                                 (datetime(2026, 12, 7, 23, 59, 59), [1497.28, "ND"] + prices(1600)[2:])],
                      extra_header_row=True)
    frame = read_sheet(rows)
    assert list(frame.index) == [pd.Timestamp("1994-01-01"), pd.Timestamp("2026-12-01")]
    assert frame.columns[0] == "rm" and frame.at[pd.Timestamp("2026-12-01"), "rm"] == 1497.28
    assert np.isnan(frame.at[pd.Timestamp("2026-12-01"), "r15"])  # ND
    assert frame.at[pd.Timestamp("2026-12-01"), "r12"] == 1750  # Punta Arenas, the last column


def test_the_workbook_reads_every_fuel_and_leaves_out_a_price_far_from_the_rest():
    october = prices(1500)
    october[6] = 2402.93  # Valparaíso, as in the CNE's October 2026 row
    data = workbook({
        "Gasolina 93 sp": sheet_rows("93 S/P", [(datetime(2025, 10, 6), prices(1400)), (datetime(2026, 10, 5), october)],
                                     extra_header_row=True),
        "Petróleo Diesel": sheet_rows("DIESEL", [(datetime(2025, 10, 6), prices(1200)), (datetime(2026, 10, 5), prices(1460))]),
        "Kerosene Doméstico": sheet_rows("KEROSENE", [(datetime(2026, 10, 5), prices(1340))]),
    })
    table, dropped = read_workbook(data)
    assert sorted(table["fuel"].unique()) == ["diesel", "gasoline_93", "kerosene"]
    assert dropped == [{"month": "2026-10", "fuel": "gasoline_93", "region": "r05", "value": 2402.93,
                        "why": dropped[0]["why"]}] and "median" in dropped[0]["why"]
    gas = national(table, "gasoline_93")
    assert gas.at[pd.Timestamp("2026-10-01"), "rm"] == 1500 and gas.at[pd.Timestamp("2026-10-01"), "regions"] == 15


def test_a_workbook_without_the_diesel_sheet_is_refused():
    data = workbook({"Gasolina 93 sp": sheet_rows("93 S/P", [(datetime(2026, 10, 5), prices(1500))])})
    with pytest.raises(ValueError, match="fuel sheets"):
        read_workbook(data)


def test_a_sheet_without_its_header_is_refused():
    with pytest.raises(ValueError, match="Fecha"):
        read_sheet([["nothing here"]] * 5)


def test_a_region_dearer_for_months_is_kept_and_a_lone_spike_is_not():
    from chilelatido.cne import clean

    months = pd.date_range("2005-01-01", periods=4, freq="MS")
    frame = pd.DataFrame({code: [500.0] * 4 for code in ["rm", "r01", "r02", "r03", "r04", "r05"]}, index=months)
    frame["r03"] = 700.0  # Copiapó's kerosene: dearer every month
    frame.loc[months[2], "r05"] = 900.0  # a lone spike
    cleaned, dropped = clean(frame, "kerosene")
    assert cleaned["r03"].notna().all()
    assert [(r["month"], r["region"]) for r in dropped] == [("2005-03", "r05")]
