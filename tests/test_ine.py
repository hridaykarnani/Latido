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


# ---------------------------------------------------------------- CPI by product (synthetic table)

SYNTHETIC_CPI_TABLE = """"Año";"Mes";"División";"Grupo";"Clase";"Subclase";"Producto";"Glosa";"Ponderación";"Índice";"Variación Mensual (%)";"Variación Acumulada (%)";"Variación 12 Meses (%)";"Incidencia Mensual (%)";"Incidencia Acumulada (%)";"Incidencia 12 Meses (%)"
"""


def synthetic_cpi_table(months=14):
    """Made-up table in INE's layout: two divisions, three products, a general row per month."""
    from chilelatido.ine import cpi_products  # noqa: F401

    rows = [SYNTHETIC_CPI_TABLE.strip()]
    weights = {"1.1.1.1.1": 50.0, "1.1.1.1.2": 30.0, "2.1.1.1.1": 20.0}
    growth = {"1.1.1.1.1": 0.002, "1.1.1.1.2": 0.010, "2.1.1.1.1": -0.001}
    for m in range(months):
        year, month = 2024 + m // 12, m % 12 + 1
        rows.append(f"{year};{month};;;;;;\"IPC General\";;100,00;;;;;;")
        rows.append(f"{year};{month};1;;;;;\"ALIMENTOS\";80,0;100,00;;;;;;")
        for code, w in weights.items():
            d, g, c, s, p = code.split(".")
            index = 100 * (1 + growth[code]) ** m
            rows.append(f"{year};{month};{d};{g};{c};{s};{p};\"Producto {code}\";{str(w).replace('.', ',')};"
                        f"{index:.2f}".replace(".", ",") + ";;;;;;")
    return ("\n".join(rows) + "\n").encode("utf-8")


def test_read_cpi_table_finds_levels_and_products():
    from chilelatido.ine import cpi_products, read_cpi_table

    table = read_cpi_table(synthetic_cpi_table())
    assert set(table["level"]) == {"general", "division", "product"}
    products = cpi_products(table)
    assert sorted(products["code"].unique()) == ["1.1.1.1.1", "1.1.1.1.2", "2.1.1.1.1"]
    assert products["weight"].max() == 50.0 and products["month"].min() == pd.Timestamp("2024-01-01")
    assert abs(products.loc[products["month"] == pd.Timestamp("2024-02-01"), "index"].iloc[1] - 101.0) < 1e-9


def test_underlying_measures_are_consistent():
    from chilelatido.ine import cpi_products, read_cpi_table, underlying

    products = cpi_products(read_cpi_table(synthetic_cpi_table(months=15)))
    trend = underlying(products, trim=0.10, threshold=3.0, min_products=1)
    assert list(trend["month"]) == ["2025-01-01", "2025-02-01", "2025-03-01"]
    latest = trend.iloc[-1]
    wide = products.pivot_table(index="month", columns="code", values="index")
    now, then = wide.iloc[-1], wide.iloc[-13]
    weights = pd.Series({"1.1.1.1.1": 50.0, "1.1.1.1.2": 30.0, "2.1.1.1.1": 20.0})
    headline = (weights * now).sum() / (weights * then).sum() * 100 - 100
    assert abs(latest["mean"] - headline) < 1e-9  # the weighted mean is the headline change
    changes = (now / then - 1) * 100
    assert abs(latest["median"] - changes["1.1.1.1.1"]) < 1e-9  # half the weight sits below the 50% product
    assert changes.min() < latest["trimmed_mean"] < changes.max()
    assert abs(latest["share_above_threshold"] - 30.0 * then["1.1.1.1.2"] / (weights * then).sum() * 100) < 1e-9


def test_product_frequency_pools_comparable_quotes():
    from chilelatido.ine import STICKY_MONTHS, product_code, product_frequency

    table = product_frequency(read_cpi_microdata(synthetic_zip()))
    row = table.iloc[0]
    # Comparable pairs: quote 1 in February (no change) and March (+10%), quote 2 in February (−10%): 2 of 3 changed.
    assert row["code"] == "1.1.1.1.1" and row["name"] == "ARROZ" and row["quotes"] == 3
    assert row["frequency"] == pytest.approx(66.667, abs=1e-3)
    assert row["duration_months"] == pytest.approx(0.910, abs=1e-3)  # -1 / ln(1/3)
    assert product_code({"DIVISION": "01", "GRUPO": "2", "CLASE": "3", "SUBCLASE": "1", "PRODUCTO": "04"}) == "1.2.3.1.4"
    assert product_code({"DIVISION": "x", "GRUPO": "2", "CLASE": "3", "SUBCLASE": "1", "PRODUCTO": "4"}) == ""
    assert STICKY_MONTHS == 4.3


def test_sticky_and_flexible_split_the_covered_basket(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.sticky import classify, sticky_flexible, sticky_panel

    ine = tmp_path / "ine"
    ine.mkdir()
    months = pd.date_range("2024-01-01", "2025-12-01", freq="MS")
    rows = []
    for i, month in enumerate(months):  # synthetic: a sticky product rising 2% a year, a flexible one 6%, rent uncovered
        rows += [{"month": month.strftime("%Y-%m-%d"), "code": "1.1.1.1.1", "name": "ARROZ", "weight": 3.0, "index": 100 * 1.06 ** (i / 12)},
                 {"month": month.strftime("%Y-%m-%d"), "code": "6.1.1.1.1", "name": "CONSULTA MEDICA", "weight": 1.0, "index": 100 * 1.02 ** (i / 12)},
                 {"month": month.strftime("%Y-%m-%d"), "code": "4.1.1.1.1", "name": "ARRIENDO", "weight": 6.0, "index": 100.0}]
    pd.DataFrame(rows).to_csv(ine / "cpi_products.csv", index=False)
    pd.DataFrame([{"code": "1.1.1.1.1", "name": "ARROZ", "quotes": 900, "frequency": 40.0, "duration_months": 1.958},
                  {"code": "", "name": "Consulta medica", "quotes": 300, "frequency": 10.0, "duration_months": 9.491}]
                 ).to_csv(ine / "cpi_product_frequency.csv", index=False)
    (tmp_path / "series").mkdir()
    d = Data(tmp_path / "series")
    table = classify(d.ine("cpi_products"), d.ine("cpi_product_frequency")).set_index("code")
    assert table.loc["1.1.1.1.1", "group"] == "flexible" and table.loc["6.1.1.1.1", "group"] == "sticky"  # matched by name
    assert table.loc["4.1.1.1.1", "group"] == "uncovered"
    changes, _ = sticky_flexible(d)
    assert abs(changes["flexible"].iloc[-1] - 6.0) < 1e-9 and abs(changes["sticky"].iloc[-1] - 2.0) < 1e-9
    panel = sticky_panel(d, F(ES))
    assert panel.reading == ("En dic 2025, los precios rígidos (los que duran en promedio más de 4,3 meses sin cambiar) "
                             "subieron 2,0% en 12 meses y los flexibles 6,0%. Los rígidos pesan 25% de la parte de la canasta "
                             "que cubren los microdatos (40% del IPC). El resto de la canasta, sin microdatos (arriendos, "
                             "servicios básicos, educación, telecomunicaciones y otros), subió 0,0%.")
