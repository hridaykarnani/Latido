"""Offline tests for national income, the gap to the trend, the recession comparison, the labor slack gauges and the
chart pieces they use. Every series here is synthetic, made up for the tests."""

from datetime import date

import numpy as np
import pandas as pd

from chilelatido.site.charts import EVENT_STEP, EVENT_ZERO, chart, event_chart
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.income import national_income, since_base
from chilelatido.site.recessions import Episode, falls, path
from chilelatido.site.slack import standardize
from chilelatido.site.trend import fit


class FakeData:
    """A stand-in for chilelatido.site.data.Data: series by key."""

    def __init__(self, series: dict):
        self.series = series
        self.today = None

    def __call__(self, key):
        return self.series.get(key)

    def freq(self, key):
        return "QUARTERLY"


def quarters(start, values):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="QS"), dtype=float)


def test_national_income_compares_each_quarter_with_a_year_earlier():
    gdp = quarters("2018-01-01", [100 + i for i in range(36)])
    income = gdp * 1.0
    income.iloc[-1] = income.iloc[-5] * 0.997  # synthetic: income 0.3% below the same quarter a year earlier
    terms = quarters("2018-01-01", [100.0] * 32 + [108.4] * 4)
    frame = national_income(FakeData({"gndi_real": income, "gdp_q": gdp, "terms_of_trade": terms}))
    last = frame.iloc[-1]
    assert round(last["income"], 1) == -0.3 and last["gdp"] > 0
    assert round(last["gap"], 6) == round(last["income"] - last["gdp"], 6) and round(last["terms"], 1) == 8.4
    when, income_growth, gdp_growth = since_base(FakeData({"gndi_real": gdp, "gdp_q": gdp}))
    assert when == gdp.index[-1] and income_growth == gdp_growth > 0


def test_a_series_on_its_trend_has_no_gap_and_a_drop_shows_as_one():
    idx = pd.date_range("2012-01-01", "2026-07-01", freq="QS")
    t = idx.year + (idx.month - 1) / 12
    s = pd.Series(np.exp(0.02 * (t - 2012)) * 100, index=idx)  # synthetic: 2% a year, every quarter
    trend, growth = fit(s, "QUARTERLY")
    assert abs(growth - (np.exp(0.02) - 1) * 100) < 1e-9
    assert abs(s.iloc[-1] / trend.iloc[-1] - 1) < 1e-9
    s2 = s.copy()
    s2[s2.index >= "2020-01-01"] *= 0.95  # a 5% drop after the window
    trend2, _ = fit(s2, "QUARTERLY")
    assert abs((s2.iloc[-1] / trend2.iloc[-1] - 1) * 100 + 5) < 1e-9
    assert fit(s[s.index >= "2018-01-01"], "QUARTERLY") is None  # too little of the window


def test_falls_need_two_quarters_in_a_row_and_paths_start_at_the_peak():
    g = quarters("2000-01-01", [100, 101, 102, 101, 100, 101, 102, 101, 103, 104, 103, 102, 101, 103])
    found = falls(g)
    assert [(e.peak.strftime("%Y-%m"), e.trough.strftime("%Y-%m")) for e in found] == [("2000-07", "2001-01"),
                                                                                          ("2002-04", "2003-01")]
    assert round(found[0].depth, 3) == round((100 / 102 - 1) * 100, 3)
    p = path(g, Episode(pd.Timestamp("2000-07-01"), pd.Timestamp("2001-01-01"), -2.0), "index")
    assert p[0] == 100 and p[-2] == 100 / 102 * 100 and p[2] == 100 / 102 * 100
    u = quarters("2000-01-01", [7.0, 7.1, 7.0, 7.5, 8.0, 8.4])
    q = path(u, Episode(pd.Timestamp("2000-07-01"), pd.Timestamp("2001-01-01"), -2.0), "points")
    assert q[0] == 0 and round(q[2], 6) == 1.0


def test_slack_gauges_count_standard_deviations_from_2019():
    idx = pd.date_range("2010-01-01", "2026-10-01", freq="MS")
    rng = np.random.default_rng(1)
    s = pd.Series(7 + rng.normal(0, 0.5, len(idx)), index=idx)  # synthetic unemployment rate
    s[s.index > "2019-09-01"] += 2.0
    z = standardize(s, -1)
    base = s[(s.index > "2018-09-01") & (s.index <= "2019-09-01")].mean()
    keep = s[~((s.index >= "2020-03-01") & (s.index <= "2021-12-01"))]
    assert abs(z.iloc[-1] - (-(s.iloc[-1] - base) / keep.std())) < 1e-12 and z.iloc[-1] < 0
    assert standardize(s[s.index >= "2019-01-01"], 1) is None  # no full year before October 2019


def test_event_charts_count_quarters_from_the_peak():
    f = F(ES, today=date(2026, 12, 25))
    c = event_chart(f, "chart-x", "PIB", [("1998–1999", pd.Series({-1: 99.0, 0: 100.0, 1: 97.0}), 2),
                                         ("Actual", pd.Series({0: 100.0, 1: 98.5}), 1)],
                    xname="trimestres desde el máximo del PIB", refs=[{"name": "", "value": 100}])
    assert c.spec["xfmt"] == "event" and c.spec["xname"].startswith("trimestres")
    first = c.spec["series"][0]["points"][0]
    assert first == [(EVENT_ZERO - EVENT_STEP).strftime("%Y-%m-%d"), 99.0]
    assert c.table_rows[0][0] == "Trimestre +1" and c.table_rows[-1][0] == "Trimestre −1"
    assert c.csv.splitlines()[0] == 'k,"1998–1999","Actual"' and c.csv.splitlines()[1] == "-1,99.0000,"
    en = event_chart(F(EN), "chart-x", "GDP", [("A", pd.Series({0: 100.0}), 1), ("B", pd.Series({0: 100.0}), 2)],
                     xname="quarters")
    assert en.table_rows[0][0] == "Quarter 0"


def test_a_dashed_series_is_a_line_drawn_dotted():
    idx = pd.date_range("2015-01-01", periods=40, freq="QS")
    s = pd.Series(range(40), index=idx, dtype=float)
    c = chart(F(ES), "chart-y", "Tendencia", [("Observado", s, 1), ("Tendencia", s * 1.01, 2, "dashed")],
              since="2015-01-01", xfmt="quarter", frequency="QUARTERLY")
    kinds = [(x["kind"], x.get("dash", False)) for x in c.spec["series"]]
    assert kinds == [("line", False), ("line", True)]
