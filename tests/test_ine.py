"""Tests for chilelatido.ine. The zip is synthetic: two quotes with the columns' real layout."""

import io
import zipfile

import pandas as pd
import pytest

from chilelatido.ine import parse_column, price_changes, read_cpi_microdata


def test_column_names_in_their_real_variety():
    assert parse_column("pm_Enero2024") == ("price", pd.Timestamp("2024-01-01"))
    assert parse_column("Pm_16_Julio2024") == ("replacement_price", pd.Timestamp("2024-07-01"))
    assert parse_column("pm_junio2025") == ("price", pd.Timestamp("2025-06-01"))
    assert parse_column("Estado_lev_Agosto2026") == ("collected", pd.Timestamp("2026-08-01"))
    assert parse_column("Cantidad_Sep2024") == ("quantity", pd.Timestamp("2024-09-01"))
    assert parse_column("Unidad_Dic2025") == ("unit", pd.Timestamp("2025-12-01"))
    assert parse_column("FUENTE") is None


def synthetic_zip():
    months = ["Enero2024", "Febrero2024", "Marzo2024"]
    short = ["Ene2024", "Feb2024", "Mar2024"]
    head = ["FUENTE", "DIVISION", "GRUPO", "CLASE", "SUBCLASE", "PRODUCTO", "VARIEDAD", "Glosa_Producto"]
    head += [f"pm_{m}" for m in months] + [f"pm_16_{m}" for m in months] + [f"Reemplaza_{m}" for m in months]
    head += [f"Estado_lev_{m}" for m in months] + [f"Cantidad_{m}" for m in short] + [f"Unidad_{m}" for m in short]
    # Quote 1: 1000 -> 1000 -> 1100. Quote 2: 500 -> 450, then a non-comparable replacement in March.
    q1 = ["1", "1", "1", "1", "1", "1", "1", "ARROZ", "1000", "1000", "1100", "0", "0", "0", "NO", "NO", "NO",
          "1", "1", "1", "1000", "1000", "1000", "G", "G", "G"]
    q2 = ["2", "1", "1", "1", "1", "1", "1", "ARROZ", "500", "450", "460", "0", "0", "470", "NO", "NO", "Si",
          "1", "1", "1", "1000", "1000", "1000", "G", "G", "G"]
    text = "\n".join("\\".join(row) for row in (head, q1, q2)) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ipc/Base anonimizada IPC 2023.csv", text.encode("utf-8"))
        archive.writestr("ipc/Diccionario datos IPC 2023.csv", "Orden;Glosa\n1;FUENTE\n")
    return buffer.getvalue()


def test_read_long_format():
    long = read_cpi_microdata(synthetic_zip())
    assert len(long) == 6 and long["month"].nunique() == 3
    march_q2 = long[(long["FUENTE"] == "2") & (long["month"] == pd.Timestamp("2024-03-01"))].iloc[0]
    assert march_q2["replacement_price"] == 470 and march_q2["replacement_accepted"]
    assert long["collected"].all() and set(long["unit"]) == {"G"}


def test_price_changes_counts_comparable_quotes_only():
    summary = price_changes(read_cpi_microdata(synthetic_zip())).set_index("month")
    feb, mar = summary.loc["2024-02-01"], summary.loc["2024-03-01"]
    assert feb["quotes"] == 2 and feb["share_changed"] == 50.0 and feb["share_down"] == 50.0
    assert feb["median_change_pct"] == pytest.approx(-10.0)
    assert mar["quotes"] == 1 and mar["share_up"] == 100.0  # quote 2 had a replacement
    assert "2024-01-01" not in summary.index


def test_price_changes_by_division():
    from chilelatido.ine import DIVISIONS, division_number

    long = read_cpi_microdata(synthetic_zip())
    long["DIVISION"] = long["DIVISION"].map(division_number)
    table = price_changes(long, by="DIVISION")
    assert {"month", "division", "example", "quotes", "share_changed"} <= set(table.columns)
    assert table["quotes"].sum() == price_changes(long)["quotes"].sum()
    assert division_number("01") == 1.0 and division_number("x") != division_number("x")  # NaN
    assert DIVISIONS[7] == ("Transporte", "Transport") and len(DIVISIONS) == 13
