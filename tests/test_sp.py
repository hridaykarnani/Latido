"""Tests for chilelatido.sp. The spreadsheets are synthetic: the real files' layout with made-up numbers."""

import io

import pandas as pd
import pytest

from chilelatido.sp import combine, read_by_contract, read_total


def workbook(rows):
    buffer = io.BytesIO()
    pd.DataFrame(rows).to_excel(buffer, index=False, header=False, sheet_name="Cotizantes ")
    return buffer.getvalue()


def total_file():
    rows = [["Número de cotizantes del Seguro de Cesantía", None], [None, None],
            ["Período\n(mes-año)", "Total Cotizantes"], [None, "Cotizantes"]]
    rows += [[pd.Timestamp(f"2025-{m:02d}-01"), 5_000_000 + 1000 * m] for m in range(1, 13)]
    rows += [[pd.Timestamp("2026-01-01"), 5_100_000], ["(1) El mes corresponde al mes de devengamiento", None]]
    return workbook(rows)


def contract_file():
    groups = ["Mes", "Contrato Indefinido", None, None, None, "Contrato Plazo Fijo, para una Obra, Servicio", None, None,
              None, "Trabajadoras de Casa Particular", None, None, None, "Total", None, None, "Total informado"]
    sexes = [None] + ["Hombres", "Mujeres", "Sin información de sexo", "Total"] * 3 + ["Hombres", "Mujeres", "Sin información de sexo"]
    rows = [["Cotizantes por tipo de contrato y sexo"] + [None] * 16, [None] * 17, groups, sexes]
    for m in range(1, 13):
        rows.append([pd.Timestamp(f"2025-{m:02d}-01"), 1, 1, 0, 3_700_000, 1, 1, 0, 1_200_000, 0, 1, 0, 100_000,
                     0, 0, 0, 5_000_000 + 1000 * m])
    return workbook(rows)


def test_read_total_keeps_month_rows_only():
    total = read_total(total_file())
    assert len(total) == 13 and total.index[0] == pd.Timestamp("2025-01-01")
    assert total.loc["2026-01-01"] == 5_100_000


def test_read_by_contract_checks_the_layout():
    table = read_by_contract(contract_file())
    assert list(table.columns) == ["indefinido", "plazo_fijo", "casa_particular", "total"]
    assert table.loc["2025-03-01", "plazo_fijo"] == 1_200_000 and len(table) == 12
    with pytest.raises(ValueError):
        read_by_contract(total_file())


def test_combine_takes_the_total_series_and_contract_types():
    table = combine(read_total(total_file()), read_by_contract(contract_file()))
    assert table.loc["2026-01-01", "total"] == 5_100_000 and pd.isna(table.loc["2026-01-01", "indefinido"])
    assert table.loc["2025-12-01", "indefinido"] == 3_700_000
