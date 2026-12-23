"""Offline tests for stacked contribution charts (kinds stack and total) and the panels that use them.
Every number is synthetic."""

import pandas as pd
import pytest

from chilelatido.site.charts import MIN_VIEW_YEARS, chart, default_view
from chilelatido.site.data import Data
from chilelatido.site.demand import gdp_contributions, gdp_contributions_panel
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.tracker_panels import imacec_stack
from chilelatido.tidy import write_series

QUARTERS = pd.date_range("2014-01-01", "2026-07-01", freq="QS")
MONTHS = pd.date_range("2014-01-01", "2026-10-01", freq="MS")


def test_stack_and_total_take_the_neutral_slot_but_lines_do_not():
    f = F(ES)
    s = pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2024-01-01", periods=3, freq="MS"))
    c = chart(f, "chart-x", "x", [("A", s, 1, "stack"), ("Otros", s, 0, "stack"), ("Total", s * 2, 0, "total")],
              since="2024-01-01")
    assert [p["kind"] for p in c.spec["series"]] == ["stack", "stack", "total"]
    with pytest.raises(ValueError):
        chart(f, "chart-y", "y", [("A", s, 0)], since="2024-01-01")  # a plain line has no neutral color
    with pytest.raises(ValueError):
        chart(f, "chart-z", "z", [("A", s, 5, "stack")], since="2024-01-01")  # nor a fifth color


def test_stacks_open_at_three_years_at_least():
    last = pd.Timestamp("2026-10-01")
    view = default_view(pd.Timestamp("2026-01-01"), pd.Timestamp("2014-01-01"), last, {"stack", "total"}, False)
    assert view == last - pd.DateOffset(years=MIN_VIEW_YEARS["stack"]) == pd.Timestamp("2023-10-01")
    # A since earlier than that is kept.
    assert default_view(pd.Timestamp("2022-01-01"), pd.Timestamp("2014-01-01"), last, {"stack"}, False) == pd.Timestamp("2022-01-01")


def write_gdp_parts(root):
    """Contributions that add up: households 1.0, government 0.3, investment −0.5, inventories 0.2, exports 0.6 and
    imports (published with the sign of their growth) 0.8, so net exports −0.2 and GDP 0.8."""
    parts = {"gdp_contrib_households": 1.0, "gdp_contrib_government": 0.3, "gdp_contrib_investment": -0.5,
             "gdp_contrib_inventories": 0.2, "gdp_contrib_exports": 0.6, "gdp_contrib_imports": 0.8,
             "gdp_contrib_total": 0.8}
    for key, value in parts.items():
        write_series(key, pd.Series(value, index=QUARTERS), root)


def test_net_exports_subtract_the_imports_published_with_a_plus_sign(tmp_path):
    write_gdp_parts(tmp_path)
    parts = gdp_contributions(Data(tmp_path))
    assert round(parts["net_exports"].iloc[-1], 9) == -0.2
    assert (parts.drop(columns="total").sum(axis=1) - parts["total"]).abs().max() < 1e-9
    assert list(parts.columns)[-1] == "total"


def test_gdp_panel_names_what_added_and_what_took_away_most(tmp_path):
    write_gdp_parts(tmp_path)
    for lang, added, took in ((ES, "lo que más aportó fue el consumo de los hogares (+1,0 pp)",
                               "lo que más restó, la inversión (−0,5 pp)"),
                              (EN, "household consumption added the most (+1.0 pp)",
                               "investment took away the most (−0.5 pp)")):
        panel = gdp_contributions_panel(Data(tmp_path), F(lang))
        assert added in panel.reading and took in panel.reading
        spec = panel.charts[0].spec
        assert [s["kind"] for s in spec["series"]] == ["stack"] * 5 + ["total"]
        assert [s["slot"] for s in spec["series"]][:5] == [1, 2, 3, 4, 0]


def test_gdp_panel_needs_every_part(tmp_path):
    write_gdp_parts(tmp_path)
    (tmp_path / "gdp_contrib_imports.csv").unlink()
    assert gdp_contributions_panel(Data(tmp_path), F(ES)) is None


def test_imacec_stack_puts_other_goods_and_taxes_together_in_gray(tmp_path):
    values = {"imacec_contrib_mining": -0.9, "imacec_contrib_industry": 0.1, "imacec_contrib_other_goods": 0.2,
              "imacec_contrib_commerce": 0.3, "imacec_contrib_services": 0.5, "imacec_contrib_taxes": -0.1,
              "imacec_contrib_total": 0.1}
    for key, value in values.items():
        write_series(key, pd.Series(value, index=MONTHS), tmp_path)
    lines = imacec_stack(Data(tmp_path), F(ES))
    assert [(name, slot, kind) for name, _, slot, kind in lines] == [
        ("Minería", 1, "stack"), ("Industria manufacturera", 2, "stack"), ("Comercio", 3, "stack"),
        ("Servicios", 4, "stack"), ("Resto de bienes e impuestos", 0, "stack"), ("Imacec", 0, "total")]
    other = lines[4][1]
    assert round(other.iloc[-1], 9) == 0.1
    parts = sum(line[1] for line in lines[:5])
    assert (parts - lines[5][1]).abs().max() < 1e-9
