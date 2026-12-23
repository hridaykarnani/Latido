"""Offline tests for the Fiscal page's rule, contributions and funds panels (chilelatido.site.fiscal_parts). Every
series and file here is synthetic; the targets are the registry's (registry/fiscal_targets.csv)."""

import json

import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fiscal_parts import (DEBT_ANCHOR, SPENDING_PARTS, TAX_PARTS, contributions_panel,
                                           debt_anchor_panel, funds_panel, read_targets, real_contributions,
                                           rule_panel, rule_rows)
from chilelatido.site.fmt import DASH, EN, ES, F
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2020-01-01", "2026-10-01", freq="MS")
LAST12 = MONTHS[-12:]
TAX_KEYS = ["fiscal_tax_vat", "fiscal_tax_income", "fiscal_tax_specific", "fiscal_tax_trade", "fiscal_tax_acts",
            "fiscal_tax_other"]


def write_taxes(root, vat_last12=110.0, prices_last12=100.0):
    """Synthetic: every tax 100 a month; VAT ``vat_last12`` and the CPI ``prices_last12`` in the last 12 months."""
    for key in TAX_KEYS:
        write_series(key, pd.Series(100.0, index=MONTHS), root)
    write_series("fiscal_tax_vat", pd.Series([vat_last12 if m in LAST12 else 100.0 for m in MONTHS], index=MONTHS), root)
    write_series("cpi_index", pd.Series([prices_last12 if m in LAST12 else 100.0 for m in MONTHS], index=MONTHS), root)


def test_contributions_add_up_to_the_real_change(tmp_path):
    write_taxes(tmp_path / "series")
    table = real_contributions(Data(tmp_path / "series"), TAX_PARTS)
    row = table.iloc[-1]
    # VAT's 12-month sum rose from 1,200 to 1,320 out of a total of 7,200 (six taxes of 1,200): +1.67%.
    assert row["total"] == pytest.approx(120 / 7200 * 100)
    assert row["IVA"] == pytest.approx(row["total"])
    assert row.drop("total").sum() == pytest.approx(row["total"])


def test_contributions_are_real(tmp_path):
    write_taxes(tmp_path / "series", vat_last12=110.0, prices_last12=110.0)
    for key in TAX_KEYS:  # every tax up 10% with prices up 10%: no real change
        write_series(key, pd.Series([110.0 if m in LAST12 else 100.0 for m in MONTHS], index=MONTHS), tmp_path / "series")
    row = real_contributions(Data(tmp_path / "series"), TAX_PARTS).iloc[-1]
    assert row["total"] == pytest.approx(0.0, abs=1e-9)


def test_tax_panel_names_the_largest_contributions(tmp_path):
    write_taxes(tmp_path / "series")
    panel = contributions_panel(Data(tmp_path / "series"), F(ES), TAX_PARTS, "chart-x", "taxes")
    assert panel.reading.startswith("La recaudación tributaria de los 12 meses a oct 2026 varió +1,7% en términos reales")
    assert "IVA aportó +1,7 pp" in panel.reading
    english = contributions_panel(Data(tmp_path / "series"), F(EN), TAX_PARTS, "chart-x", "taxes").reading
    assert "VAT added +1.7 pp" in english
    # Income taxes ahead: a plural subject takes a plural verb.
    write_series("fiscal_tax_income", pd.Series([130.0 if m in LAST12 else 100.0 for m in MONTHS], index=MONTHS),
                 tmp_path / "series")
    reading = contributions_panel(Data(tmp_path / "series"), F(ES), TAX_PARTS, "chart-x", "taxes").reading
    assert ": impuestos a la renta aportaron +5,0 pp y IVA, +1,7 pp." in reading
    # A part's series missing: no panel.
    assert contributions_panel(Data(tmp_path / "series"), F(ES), SPENDING_PARTS, "chart-y", "spending") is None


def test_targets_come_from_the_decrees():
    targets = read_targets()
    assert targets.loc[2026, "target"] == -2.6 and targets.loc[2030, "target"] == -1.5
    assert targets.loc[2025, "target"] == -1.6 and targets.loc[2024, "target"] == -1.9
    assert all(str(s).startswith("https://") for s in targets["source"])
    assert DEBT_ANCHOR == 45.0


def write_structural(data_root, seen_at: str | None = None):
    """Synthetic Dipres file: a structural balance of -1 every year and -3.7 in 2025, actual -2.8 in 2025."""
    years = list(range(2001, 2026))
    frame = pd.DataFrame({"year": years, "structural": [-1.0] * 24 + [-3.7], "actual": [-0.5] * 24 + [-2.8],
                          "revenue": 21.0, "structural_revenue": 20.0, "spending": 23.0})
    (data_root / "dipres").mkdir(parents=True, exist_ok=True)
    frame.to_csv(data_root / "dipres" / "structural.csv", index=False)
    if seen_at is not None:
        (data_root / "dipres" / "source.json").write_text(json.dumps({"last_year": 2025, "last_year_seen_at": seen_at}))


def test_rule_panel_compares_the_balance_with_its_target(tmp_path):
    (tmp_path / "series").mkdir()
    write_structural(tmp_path)
    d = Data(tmp_path / "series")
    panel = rule_panel(d, F(ES))
    assert panel.reading == ("En 2025 el balance estructural del Gobierno Central fue −3,7% del PIB, frente a una meta de "
                             "−1,6% (2,1 puntos por debajo). El balance efectivo, −2,8%. El Decreto N°486 de 2026 del "
                             "Ministerio de Hacienda fija metas de −2,6% en 2026 a −1,5% en 2030.")
    english = rule_panel(d, F(EN)).reading
    assert english.endswith("The Finance Ministry's Decree No. 486 of 2026 sets targets from −2.6% in 2026 to "
                            "−1.5% in 2030.")
    chart = panel.charts[0]
    assert chart.id == "es-chart-structural-balance" and chart.spec["xfmt"] == "year"
    names = [series["name"] for series in chart.spec["series"]]
    assert names == ["Balance estructural", "Balance efectivo", "Meta"]
    assert chart.table_rows[0][0] == "2030"  # the table runs from the last target back
    (tmp_path / "none" / "series").mkdir(parents=True)
    assert rule_panel(Data(tmp_path / "none" / "series"), F(ES)) is None


def test_rule_rows_date_the_structural_balance_only_when_a_pull_saw_it(tmp_path):
    (tmp_path / "series").mkdir()
    write_structural(tmp_path)
    row = rule_rows(Data(tmp_path / "series"), F(ES))[-1]
    assert (row.label, row.value, row.period, row.change) == ("Balance estructural, % del PIB", "−3,7%", "2025",
                                                              "meta −1,6%")
    assert str(row.released) == DASH
    write_structural(tmp_path, seen_at="2027-05-04T13:20:00+00:00")
    row = rule_rows(Data(tmp_path / "series"), F(ES))[-1]
    assert str(row.released) not in ("", DASH)


def test_debt_anchor_reading(tmp_path):
    quarters = pd.date_range("2024-01-01", "2026-07-01", freq="QS")
    write_series("fiscal_debt_gdp", pd.Series([41.0 + 0.4 * i for i in range(len(quarters))], index=quarters),
                 tmp_path / "series")
    reading = debt_anchor_panel(Data(tmp_path / "series"), F(ES)).reading
    # Q3 2026: 41 + 0.4 * 10 = 45.0, a year earlier 43.4.
    assert reading.startswith("Al 3er trim. 2026, la deuda bruta del Gobierno Central equivalía al 45,0% del PIB "
                              "(+1,6 pp en un año), 0,0 puntos bajo el ancla de 45% del PIB")


def test_funds_panel_in_dollars(tmp_path):
    months = pd.date_range("2024-01-01", "2026-10-01", freq="MS")
    write_series("fiscal_fees_usd", pd.Series(4000.0, index=months), tmp_path / "series")
    write_series("fiscal_frp_usd", pd.Series([9000.0 + 50 * i for i in range(len(months))], index=months),
                 tmp_path / "series")
    write_series("fiscal_treasury_other_usd", pd.Series(3500.0, index=months), tmp_path / "series")
    d = Data(tmp_path / "series")
    reading = funds_panel(d, F(ES)).reading
    assert reading == ("A fines de oct 2026, el Fondo de Estabilización Económica y Social (FEES) valía US$ 4.000 "
                       "millones y el Fondo de Reserva de Pensiones (FRP), US$ 10.650 millones. Un año antes, US$ 4.000 "
                       "millones y US$ 10.050 millones. Los demás activos financieros del Tesoro sumaban US$ 3.500 "
                       "millones.")
    row = [r for r in rule_rows(d, F(ES)) if r.label.startswith("Fondos soberanos")][0]
    assert (row.value, row.period) == ("14.650", "oct 2026")
    assert row.change.startswith("+4,3%")  # 14,650 against 14,050


def write_projections(data_root):
    """Synthetic projections file: an IFP 3T26 and an older IFP 2T26 (made-up numbers)."""
    rows = [("IFP 2T26", 2026, "structural", -2.6), ("IFP 3T26", 2026, "structural", -2.3),
            ("IFP 3T26", 2026, "actual", -1.8), ("IFP 3T26", 2027, "structural", -1.8),
            ("IFP 3T26", 2026, "gross_debt", 42.7), ("IFP 3T26", 2029, "gross_debt", 44.0),
            ("IFP 3T26", 2030, "gross_debt", 43.9)]
    frame = pd.DataFrame(rows, columns=["report", "year", "measure", "value"]).assign(kind="projection", url="")
    (data_root / "dipres").mkdir(parents=True, exist_ok=True)
    frame.to_csv(data_root / "dipres" / "projections.csv", index=False)


def test_projections_join_the_rule_and_the_debt_readings(tmp_path):
    write_structural(tmp_path)
    write_projections(tmp_path)
    quarters = pd.date_range("2024-01-01", "2026-07-01", freq="QS")
    write_series("fiscal_debt_gdp", pd.Series(44.7, index=quarters), tmp_path / "series")
    d = Data(tmp_path / "series")
    rule = rule_panel(d, F(ES))
    assert rule.reading.endswith("En el Informe de Finanzas Públicas del tercer trimestre de 2026, la Dirección de "
                                 "Presupuestos proyecta un balance estructural de −2,3% para 2026 y −1,8% para 2027.")
    names = [series["name"] for series in rule.charts[0].spec["series"]]
    assert "Proyección de la Dipres (IFP 3T26)" in names
    english = rule_panel(d, F(EN)).reading
    assert "In the public finance report for the third quarter of 2026, the budget office projects" in english
    debt = debt_anchor_panel(d, F(ES)).reading
    assert debt.endswith("proyecta una deuda bruta de 42,7% del PIB al cierre de 2026, con un máximo de 44,0% en 2029, "
                         "bajo el ancla de 45%.")
    row = [r for r in rule_rows(d, F(ES)) if r.label.startswith("Balance estructural proyectado")][0]
    assert (row.value, row.period, row.change, row.note) == ("−2,3%", "2026", "meta −2,6%", "Dipres, IFP 3T26")
