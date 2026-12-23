"""Offline tests for the currencies section (chilelatido.site.currencies). Every quote here is synthetic."""

import pandas as pd

from chilelatido.site.currencies import change_12m, currencies_section
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series


def quotes(start: float, end: float, days: pd.DatetimeIndex) -> pd.Series:
    """A quote per dollar moving in a straight line from ``start`` to ``end``."""
    return pd.Series([start + (end - start) * i / (len(days) - 1) for i in range(len(days))], index=days)


def write_all(root, moves):
    days = pd.bdate_range("2024-06-03", "2026-12-22")
    for key, (start, end) in moves.items():
        write_series(key, quotes(start, end, days), root)


MOVES = {  # units per dollar: a fall is a stronger currency
    "usd_observed": (950.0, 1000.0),  # weaker peso
    "fx_pen": (3.8, 3.6),
    "fx_cop": (4000.0, 3800.0),
    "fx_mxn": (18.0, 21.0),  # the weakest
    "fx_brl": (5.5, 4.5),  # the strongest
    "fx_eur": (0.95, 0.90),
    "fx_cny": (7.2, 7.1),
}


def test_change_12m_is_the_change_in_dollar_value():
    days = pd.bdate_range("2025-01-01", "2026-01-02")
    s = pd.Series(1000.0, index=days)
    s.iloc[-1] = 800.0  # 1,000 pesos per dollar a year earlier, 800 now: the peso is worth 25% more
    assert round(change_12m(s, days[-1]), 6) == 25.0


def test_reading_ranks_the_region(tmp_path):
    write_all(tmp_path / "series", MOVES)
    section = currencies_section(Data(tmp_path / "series"), F(ES))
    reading = section.panels[0].reading
    assert reading.startswith("En los 12 meses al 22 dic 2026, el peso chileno se depreció ")
    assert "la de mejor desempeño fue el real brasileño (+" in reading and "la de peor, el peso mexicano (−" in reading
    assert " El euro se apreció " in reading
    english = currencies_section(Data(tmp_path / "series"), F(EN)).panels[0].reading
    assert "the Chilean peso lost " in english and "the Brazilian real did best" in english
    assert [row.label for row in section.bars[0].rows][0] == "Real brasileño"


def test_missing_currencies(tmp_path):
    write_all(tmp_path / "series", {k: v for k, v in MOVES.items() if k != "fx_brl"})
    assert currencies_section(Data(tmp_path / "series"), F(ES)) is None


def test_chart_refuses_a_fifth_color():
    import pytest

    from chilelatido.site.charts import chart

    lines = [(str(i), pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-01-01", "2026-02-01"])), i) for i in range(1, 6)]
    with pytest.raises(ValueError, match="color slot 5"):
        chart(F(ES), "chart-test", "Prueba", lines, since="2026-01-01")
