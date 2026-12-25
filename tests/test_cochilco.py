"""Offline tests for chilelatido.cochilco. Every text and page here is synthetic: written for the tests in the layout
pypdf gives Cochilco's PDFs (La Rueda and the monthly summary) and its WP File Download listings, with made-up prices."""

import pandas as pd
import pytest

from chilelatido import cochilco

RUEDA = """
                                                                        La Rueda
                                                                  COMISIÓN CHILENA DEL COBRE
                                     COBRE
             Cotizaciones en Bolsa de Metales de Londres (LME)
                                      Cobre Grado A                                  Evolución Precio del Cobre LME
                                 diciembre 24, 2026                          Variación %       720
                                                               ¢US$/lb                    día  anterior
                 Contado                             541,862                 0,87
                 Futuro 3 Meses                  544,311                 0,75
                     15-diciembre-2027           547,486                 0,67
                 Promedios                                                                Variación %
                   Mes anterior                      597,194                              año anterior
                   Año a la fecha                  608,014                35,19
                                                                US$/TM
                 Contado                            11.946,00                0,87          520
                 Futuro 3 meses                12.000,00                0,75
             Cotizaciones en Bolsa de Nueva York Mercantile Exchange (COMEX)
                                                                                       OTROS METALES Y LITIO
                                                  Cotizaciones en Bolsa de Metales de Londres Contado (LME)
                                                        Aluminio                                            2.657,0        120,52               -4,08
"""

CLOSED = """
                                      Cobre Grado A
                                 diciembre 28, 2026                          Variación %
                 Contado                             Feriado
                 Futuro 3 Meses                  Feriado
"""

MONTHLY = """
                                                                  RESUMEN PRECIOS DIARIOS B.M.L. COBRE GRADO "A"
                                                                  LONDON METAL EXCHANGE REFINED COPPER DAILY PRICES
                                                                                                   NOVIEMBRE 2026
           DÍA/ DAY                    CONTADO/ SPOT       FUTURO/ FUTURE (3)   BACKWARDATION (2)      CONTADO/ SPOT
               1
               2                            14.380,0                                       14.242,0                                         -138,00                 652,266                                        646,006
               3                            14.110,5                                       14.001,0                                         -109,50                 640,042                                        635,075
               7
              30                           12.177,0                                       12.173,0                                             -4,00                 552,340                                        552,158
 Promedio/Noviembre                                                   13.112,17 13.165,88                                           53,71 -                                      597,194
         31-12-2025147.425 451.833                                        145.342
"""

LISTING = """
<ul class="wpfd-tree-categories-files"><li class="directory open expanded"><a class="catlink" href="#"><span>DICIEMBRE 2026</span></a><ul>
<li class="file ext pdf"><a class="wpfd-file-link" data-category_id="1042" data-id="17273"
 href="https://www.cochilco.cl/web/download/1042/diciembre-2026/17273/rueda-24-12-2026.pdf" title="Rueda 24-12-2026"><span class="title">Rueda 24-12-2026</span></a></li>
<li class="file ext pdf"><a class="wpfd-file-link" href="https://www.cochilco.cl/web/download/1042/diciembre-2026/17149/rueda-08-12-2026-2.pdf" title="Rueda 08-12-2026"><span class="title">Rueda 08-12-2026</span></a></li>
</ul></li></ul>
<a class="wpfd-file-link" href="https://www.cochilco.cl/web/download/1012/2026/17118/noviembre-2026.pdf" title="Noviembre 2026">Noviembre 2026</a>
<a class="wpfd-file-link" href="https://www.cochilco.cl/web/download/866/2024/12802/octubre2024.pdf" title="Octubre2024">Octubre2024</a>
<a href="https://www.cochilco.cl/web/download/99/informe-de-gestion/17145/informe.pdf">Informe de Gestión</a>
"""


def test_numbers_are_read_in_chilean_format():
    assert cochilco.number("14.380,0") == 14380.0
    assert cochilco.number("-0,06") == -0.06
    assert cochilco.number("541,862") == 541.862


def test_la_rueda_gives_the_day_and_the_cash_and_three_month_prices():
    row = cochilco.parse_rueda(RUEDA)
    assert row["date"] == pd.Timestamp("2026-12-24")
    assert row["cash_clb"] == 541.862 and row["three_month_clb"] == 544.311
    assert row["cash_usd_t"] == 11946.0 and row["three_month_usd_t"] == 12000.0
    assert row["kind"] == "diaria"


def test_an_older_layout_with_tonnes_first_is_read_the_same():
    older = """
                                      Cobre Grado A
                                 enero 3, 2024                          Variación % dia anterior
    US$/TM
    Contado 8.381,00 -0,58
    Futuro 3 meses 8.482,00 -0,67
    ¢US$/lb
    Contado 380,156 -0,58
    Futuro 3 Meses 384,737 -0,67
                                                     OTROS  METALES
"""
    row = cochilco.parse_rueda(older)
    assert row["date"] == pd.Timestamp("2024-01-03")
    assert row["cash_clb"] == 380.156 and row["cash_usd_t"] == 8381.0
    assert row["three_month_clb"] == 384.737 and row["three_month_usd_t"] == 8482.0


def test_a_day_the_lme_was_closed_gives_no_row():
    assert cochilco.parse_rueda(CLOSED) is None


def test_a_cash_price_that_disagrees_with_its_tonne_price_is_refused():
    with pytest.raises(ValueError):
        cochilco.parse_rueda(RUEDA.replace("11.946,00", "12.946,00"))


def test_the_monthly_summary_gives_every_trading_day():
    frame = cochilco.parse_monthly(MONTHLY)
    assert list(frame.index) == [pd.Timestamp(d) for d in ("2026-11-02", "2026-11-03", "2026-11-30")]
    assert frame.loc["2026-11-02", "cash_usd_t"] == 14380.0
    assert frame.loc["2026-11-02", "cash_clb"] == 652.266
    assert frame.loc["2026-11-30", "three_month_clb"] == 552.158
    assert set(frame["kind"]) == {"mensual"}


def test_a_blank_contango_column_and_a_dashed_month_header_are_read():
    text = """
                                                            RESUMEN PRECIOS DIARIOS B.M.L. COBRE GRADO  "A"
                                                                                              MARZO - 2025
                     28                                  9.795,00                                                   9.834,00                                                 39,00                         444,294                                            446,063
                     29
                     30
                     31                                  9.673,00                                                   9.721,00                                                                                   438,760                                            440,937
         Promedio/Marzo                9.731,07                  9.762,50                   31,43                  441,394               442,820                   1,43
"""
    frame = cochilco.parse_monthly(text)
    assert list(frame.index.strftime("%m-%d")) == ["03-28", "03-31"]
    assert frame.loc["2025-03-31", "cash_clb"] == 438.760 and frame.loc["2025-03-31", "three_month_clb"] == 440.937


def test_listings_give_days_and_months_newest_first():
    days = cochilco.daily_links(LISTING)
    assert [str(d) for d, _ in days] == ["2026-12-24", "2026-12-08"]
    assert days[1][1].endswith("rueda-08-12-2026-2.pdf")
    months = cochilco.monthly_links(LISTING)
    assert [str(m) for m, _ in months] == ["2026-11-01", "2024-10-01"]


def test_a_monthly_summary_replaces_the_daily_rows_but_not_the_reverse():
    daily = pd.DataFrame([cochilco.parse_rueda(RUEDA.replace("diciembre 24", "noviembre 30").replace("541,862", "552,340")
                                               .replace("11.946,00", "12.177,00"))]).set_index("date")
    daily.loc[pd.Timestamp("2026-11-30"), "cash_clb"] = 552.0  # a day's figure that the summary later corrects
    monthly = cochilco.parse_monthly(MONTHLY)
    merged = cochilco.merge(daily, monthly)
    assert merged.loc["2026-11-30", "kind"] == "mensual" and merged.loc["2026-11-30", "cash_clb"] == 552.340
    again = cochilco.merge(merged, daily)
    assert again.loc["2026-11-30", "kind"] == "mensual"


def test_cash_price_in_dollars_a_pound():
    frame = cochilco.parse_monthly(MONTHLY)
    series = cochilco.cash_usd_lb(frame)
    assert series.loc["2026-11-02"] == pytest.approx(6.52266)
