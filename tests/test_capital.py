"""Offline tests for the capital flows section (chilelatido.site.capital). Every series here is synthetic."""

import pandas as pd

from chilelatido.site.capital import capital_rows, capital_section, twelve_months
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series


def write_flows(root, portfolio=-100.0, pensions=250.0, reserves=-50.0):
    months = pd.date_range("2023-01-01", "2026-10-01", freq="MS")
    write_series("fa_fdi_liabilities", pd.Series(1000.0, index=months), root)  # synthetic, US$ millions a month
    write_series("fa_portfolio_liabilities", pd.Series(portfolio, index=months), root)
    write_series("fa_pension_portfolio", pd.Series(pensions, index=months[:-1]), root)  # one month shorter
    write_series("fa_reserves", pd.Series(reserves, index=months), root)
    quarters = pd.date_range("2023-01-01", "2026-07-01", freq="QS")
    write_series("niip_gdp", pd.Series([-20.0] * (len(quarters) - 4) + [-18.0, -17.0, -16.0, -15.5], index=quarters), root)
    write_series("iip_reserves", pd.Series(45000.0, index=quarters), root)
    write_series("iip_pension_assets", pd.Series(90000.0, index=quarters), root)


def test_twelve_month_sums_stop_at_the_shortest_flow(tmp_path):
    write_flows(tmp_path / "series")
    when, sums = twelve_months(Data(tmp_path / "series"))
    assert when == pd.Timestamp("2026-09-01")  # pension funds stop a month earlier
    assert sums["fa_fdi_liabilities"][when] == 12000.0


def test_readings_follow_the_signs(tmp_path):
    write_flows(tmp_path / "series")
    section = capital_section(Data(tmp_path / "series"), F(ES))
    flows, position = section.panels
    assert flows.reading == (
        "En los 12 meses a sept 2026, la inversión extranjera directa en Chile sumó US$ 12.000 millones. Los no residentes "
        "vendieron US$ 1.200 millones netos de acciones y bonos chilenos, y los fondos de pensiones invirtieron "
        "US$ 3.000 millones netos en acciones y bonos del exterior. Las reservas internacionales del Banco Central bajaron "
        "en US$ 600 millones por transacciones.")
    assert position.reading == (
        "Al cierre del 3er trim. 2026, los pasivos de Chile con el exterior superaban a sus activos en 15,5% del PIB (posición neta de "
        "−15,5%, frente a −20,0% un año antes). Los fondos de pensiones tenían US$ 90.000 millones en el exterior y el Banco "
        "Central, US$ 45.000 millones en reservas internacionales.")
    write_flows(tmp_path / "other", portfolio=50.0, pensions=-10.0, reserves=5.0)
    english = capital_section(Data(tmp_path / "other"), F(EN)).panels[0].reading
    assert "Non-residents made net purchases of US$600 million of Chilean shares and bonds" in english
    assert "pension funds made net sales of US$120 million of foreign shares and bonds" in english
    assert english.endswith("The Banco Central's reserves rose by US$60 million through transactions.")


def test_rows_and_missing_data(tmp_path):
    write_flows(tmp_path / "series")
    rows = capital_rows(Data(tmp_path / "series"), F(ES))
    assert [r.value for r in rows] == ["US$ 12.000 millones", "−15,5%"]
    assert rows[1].change.startswith("+4,5 pp")
    (tmp_path / "empty").mkdir()
    assert capital_section(Data(tmp_path / "empty"), F(ES)) is None and capital_rows(Data(tmp_path / "empty"), F(ES)) == []


def test_portfolio_split_into_bonds_and_shares(tmp_path):
    write_flows(tmp_path / "series", portfolio=-100.0)
    months = pd.date_range("2023-01-01", "2026-10-01", freq="MS")
    write_series("fa_portfolio_liab_debt", pd.Series(-70.0, index=months), tmp_path / "series")  # synthetic
    write_series("fa_portfolio_liab_equity", pd.Series(-30.0, index=months), tmp_path / "series")
    reading = capital_section(Data(tmp_path / "series"), F(ES)).panels[0].reading
    assert ("vendieron US$ 1.200 millones netos de acciones y bonos chilenos (en bonos, ventas netas por US$ 840 "
            "millones; en acciones y cuotas de fondos, ventas netas por US$ 360 millones)") in reading
