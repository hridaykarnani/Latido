"""Offline tests for the CMF index-fund reader and the daily IPSA estimate.

The page below is synthetic: it copies the layout of the CMF's fund query (fm.fm_bpr_dia.php),
whose script holds obj_columns, obj_myrows and obj_data with a trailing comma, but the numbers are made up.
"""

from datetime import datetime, timezone

import pandas as pd

from chilelatido import site
from chilelatido.cmf import number, parse_fund_page, scale_to_monthly, trading_days
from chilelatido.tidy import write_series

SYNTHETIC_PAGE = """<div id="grilla"> <script type="text/javascript"> var obj_columns=["14/12/2026","15/12/2026",
"16/12/2026","17/12/2026","18/12/2026","19/12/2026","20/12/2026","21/12/2026"];var obj_myrows = ['RUN','Tipo de fondo (2)',
'Administradora','Serie','Moneda en que contabiliza el fondo','Patrimonio (1)','Numero de participes','Valor cuota'];
var obj_data = [['9019-0','9019-0','9019-0','9019-0','9019-0','9019-0','9019-0','9019-0'],['5','5','5','5','5','5','5','5'],
['','','','','','','',''],['UNICA','UNICA','UNICA','UNICA','UNICA','UNICA','UNICA','UNICA'],
['PESOS','PESOS','PESOS','PESOS','PESOS','PESOS','PESOS','PESOS'],
['100.000,00','100.000,00','100.000,00','100.000,00','100.000,00','100.000,00','100.000,00','100.000,00'],
['38','38','38','38','38','38','38','38'],
['5.000,00','5.050,00','5.000,00','4.950,00','5.100,00','5.099,95','5.099,90','5.150,00'],]; var obj = new Active.Controls.Grid;
</script></div>"""


def test_number_reads_chilean_format():
    assert number("5.011,27") == 5011.27 and number("176.197,57") == 176197.57 and number("38") == 38.0
    assert pd.isna(number("")) and pd.isna(number("-"))


def test_parse_fund_page_reads_the_share_value():
    values = parse_fund_page(SYNTHETIC_PAGE)
    assert len(values) == 8 and values.iloc[0] == 5000.0 and values.loc["2026-12-21"] == 5150.0
    assert parse_fund_page(SYNTHETIC_PAGE, row="Patrimonio (1)").iloc[0] == 100000.0


def test_trading_days_drop_weekends_and_quiet_weekdays():
    days = pd.date_range("2026-12-14", "2026-12-21", freq="D")
    values = pd.Series([100, 101, 101.0001, 102, 103, 103, 103, 104], index=days, dtype=float)
    kept = trading_days(values)
    # Saturday and Sunday go; Wednesday the 16th moved 0.0001%, fees only: a holiday.
    assert list(kept.index.day) == [14, 15, 17, 18, 21]


def test_scaling_matches_the_monthly_average_and_follows_the_fund_after():
    days = pd.bdate_range("2026-10-01", "2026-12-21")
    fund = pd.Series([5000 * 1.001 ** i for i in range(len(days))], index=days)
    monthly = pd.Series([11000.0, 11300.0], index=pd.to_datetime(["2026-10-01", "2026-11-01"]))
    estimate, factors = scale_to_monthly(fund, monthly)
    for month, official in zip(["2026-10", "2026-11"], monthly):
        assert abs(estimate[month].mean() - official) < 1e-6
    december = estimate["2026-12"]
    assert abs(december.iloc[0] / estimate["2026-11"].iloc[-1] - 1.001) < 1e-9  # moves with the fund
    assert len(factors) == 2


def test_site_shows_the_estimate_when_yahoo_is_missing(tmp_path):
    root = tmp_path / "data"
    days = pd.date_range("2025-01-01", "2026-12-21", freq="D")
    fund = pd.Series([4000 + 2 * i for i in range(len(days))], index=days, dtype=float)
    (root / "cmf").mkdir(parents=True)
    fund.rename("value").rename_axis("date").to_frame().to_csv(root / "cmf" / "ipsa_fund.csv", date_format="%Y-%m-%d")
    months = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
    write_series("ipsa", pd.Series([9000.0 + 50 * i for i in range(len(months))], index=months), root / "series")
    site.build(root / "series", tmp_path / "out", now=datetime(2026, 12, 22, tzinfo=timezone.utc),
               calendar_path=tmp_path / "none.csv")
    markets = (tmp_path / "out" / "mercados" / "index.html").read_text()
    spanish = markets.split('<div class="lang-version" lang="en" hidden>')[0]
    assert "IPSA, puntos, estimación diaria" in spanish and "ETF It Now MSCI IPSA" in spanish
    assert "Índice IPSA, estimación diaria" in spanish
