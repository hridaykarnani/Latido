"""Offline tests for Comercio's trade credit section and Internacional's world markets. All the series and files below
are synthetic, made up for the tests."""

import json

import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series


def months(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"))


def write_icce(root, spot=24.0, up_to_30=60.0, over=(11.0, 3.0, 2.0)):
    n = 30
    for key, share in zip(["d000", "d030", "d060", "d090", "d091"], (spot, up_to_30, *over)):
        write_series(f"icce_amount_{key}", months([share * 10.0] * n), root)  # synthetic: shares of 1,000 a month
    for key, days in zip(["d030", "d060", "d090", "d091"], (12.0, 45.0, 80.0, 150.0)):
        write_series(f"icce_term_{key}", months([days] * n), root)


def test_trade_credit_shares_and_average_term(tmp_path):
    from chilelatido.site.trade_credit import icce_twelve_months, trade_credit_measures, trade_credit_section

    root = tmp_path / "series"
    write_icce(root)
    shares, term = icce_twelve_months(Data(root))
    assert shares.iloc[-1]["d000"] == pytest.approx(24.0) and shares.iloc[-1][["d060", "d090", "d091"]].sum() == pytest.approx(16.0)
    # credit sales 760 a month: (600*12 + 110*45 + 30*80 + 20*150) / 760
    assert term.iloc[-1] == pytest.approx((600 * 12 + 110 * 45 + 30 * 80 + 20 * 150) / 760)
    section = trade_credit_section(Data(root), F(ES))
    reading = section.panels[0].reading
    assert reading.startswith("En los 12 meses a jun 2026, 24,0% de las ventas entre empresas con factura electrónica fue "
                              "al contado, 60,0% con un plazo de hasta 30 días y 16,0% a más de 30 días.")
    assert "El plazo promedio de las ventas a crédito fue de 23,1 días." in reading
    values = trade_credit_measures(Data(root))
    assert values["icce_over30_share_12m"]["value"] == pytest.approx(16.0)


def test_trade_credit_needs_every_tranche(tmp_path):
    from chilelatido.site.trade_credit import trade_credit_section

    root = tmp_path / "series"
    write_series("icce_amount_d000", months([1.0] * 30), root)
    assert trade_credit_section(Data(root), F(ES)) is None


def write_closes(path, values, source, start="2025-11-01"):
    path.parent.mkdir(parents=True, exist_ok=True)
    days = pd.bdate_range(start, periods=len(values))
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "close": values}).to_csv(path, index=False)
    path.with_suffix(".json").write_text(json.dumps({"source": source}))


def test_world_markets_show_licensed_data_without_offering_it(tmp_path):
    from chilelatido.globalmarkets import SOURCES
    from chilelatido.site.world import world_markets_section

    root = tmp_path / "data"
    write_series("gold", pd.Series([3000.0] * 300 + [3600.0], index=pd.bdate_range("2025-11-03", periods=301)), root / "series")
    write_closes(root / "licensed" / "vix_daily.csv", [20.0] * 299 + [15.0], SOURCES["vix"].name)
    write_closes(root / "licensed" / "bitcoin_daily.csv", [50000.0] * 300, "someone else")  # a file from another source
    fred = root / "fred" / "dgs10.csv"
    fred.parent.mkdir(parents=True)
    pd.DataFrame({"date": pd.bdate_range("2025-11-03", periods=301).strftime("%Y-%m-%d"),
                  "value": [4.0] * 300 + [4.25]}).to_csv(fred, index=False)
    section = world_markets_section(Data(root / "series"), F(EN))
    charts = {view.id: view for p in section.panels for c in p.charts for view in (c.views if c.is_switch else [c])}
    assert "en-chart-vix" in charts and not charts["en-chart-vix"].csv  # licensed: shown, not offered for download
    assert charts["en-chart-gold"].csv and charts["en-chart-gold-change"].csv and charts["en-chart-us-10y"].csv
    assert "en-chart-bitcoin" not in charts  # its file names another source
    rows = {r.label: r for r in section.tables[0].rows}
    assert rows["10-year US Treasury, %"].change == "+25 bp over a year"
    assert rows["Gold, US$ per ounce"].change == "+20.0% over a year"


def test_prices_dated_ahead_are_not_shown_before_their_day(tmp_path):
    root = tmp_path / "series"
    days = pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-24"])
    write_series("copper_lme", pd.Series([5.3, 5.4, 5.5], index=days), root)
    write_series("usd_observed", pd.Series([1000.0, 1001.0, 1002.0], index=days), root)
    d = Data(root, today=pd.Timestamp("2026-12-23").date())
    assert d("copper_lme").index[-1] == pd.Timestamp("2026-12-23")
    assert d("usd_observed").index[-1] == pd.Timestamp("2026-12-24")  # only the listed prices are cut
