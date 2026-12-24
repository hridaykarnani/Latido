"""Supermarket sales and tourism on the Actividad page, from two of INE's monthly surveys as the Banco Central's
database carries them: the supermarket sales index (ISUP, constant prices, base 2018 = 100, released with the
Índice de Actividad del Comercio) and the monthly survey of tourist accommodation (EMAT: overnight stays, arrivals
and the room occupancy rate, since July 2016)."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, level_change, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, last
from chilelatido.site.home import Panel, Row, _row_growth

PRE_PANDEMIC = 2019  # the year the tourism reading compares the last 12 months with


def supermarket_panel(d: Data, f: F) -> Panel | None:
    """ISUP: INE's seasonally adjusted index as the level and the original series' 12-month change, as INE reports it."""
    t = f.t
    original, adjusted = d("supermarket_sales_real"), d("supermarket_sales_real_sa")
    if original is None or adjusted is None or len(original) < 13:
        return None
    yoy = year_change(original, "MONTHLY")
    when, value = last(yoy)
    month = adjusted.pct_change(fill_method=None).dropna() * 100
    m_when, m_value = last(month)
    year_to_date = ytd_change(original)
    sa_text = (t(f" En la serie desestacionalizada del INE {'subieron' if m_value > 0 else 'cayeron'} {f.pct(abs(m_value))} "
                 f"respecto del mes anterior.",
                 f" In INE's seasonally adjusted series they {'rose' if m_value > 0 else 'fell'} {f.pct(abs(m_value))} "
                 f"from the month before.") if m_when == when else "")
    ytd_text = (t(f" En lo que va del año acumulan {f.pct(year_to_date, signed=True)}.",
                  f" So far this year they are {'up' if year_to_date >= 0 else 'down'} {f.pct(abs(year_to_date))}.")
                if year_to_date is not None else "")
    reading = t(f"En {f.period(when, 'MONTHLY')}, las ventas de supermercados a precios constantes fueron "
                f"{f.pct(abs(value))} {'mayores' if value >= 0 else 'menores'} que un año antes.",
                f"In {f.period(when, 'MONTHLY')}, supermarket sales at constant prices were {f.pct(abs(value))} "
                f"{'higher' if value >= 0 else 'lower'} than a year earlier.") + sa_text + ytd_text
    level = chart(f, "chart-supermarkets-level", t("Ventas de supermercados a precios constantes, desestacionalizadas, "
                                                   "índice 2018 = 100",
                                                   "Supermarket sales at constant prices, seasonally adjusted, index 2018 = 100"),
                  [(t("Ventas de supermercados (ISUP)", "Supermarket sales (ISUP)"), adjusted, 1)],
                  since="2015-01-01", unit="", decimals=1)
    change = chart(f, "chart-supermarkets", t("Ventas de supermercados a precios constantes, variación en 12 meses, %",
                                              "Supermarket sales at constant prices, 12-month change, %"),
                   [(t("Ventas de supermercados (ISUP)", "Supermarket sales (ISUP)"), yoy, 1)],
                   since="2015-01-01", signed=True, refs=[{"name": "", "value": 0}])
    return Panel(
        t("Ventas de supermercados", "Supermarket sales"), reading, [level_change(f, level, change)],
        t("Índice de Ventas de Supermercados (ISUP) del INE, base 2018 = 100, deflactado por el INE. Nivel: la serie "
          "desestacionalizada y corregida por efecto calendario del INE. Variación: la serie original frente al mismo mes "
          "del año anterior, como la informa el INE. Sale con el Índice de Actividad del Comercio, a fines del mes siguiente.",
          "INE's supermarket sales index (ISUP), base 2018 = 100, deflated by INE. Level: INE's seasonally and calendar "
          "adjusted series. Change: the original series against the same month a year earlier, as INE reports it. Released "
          "with the Índice de Actividad del Comercio, at the end of the following month."),
    )


def ytd_change(s: pd.Series | None) -> float | None:
    """The months of the latest year against the same months a year earlier, % (as INE's 'acumulado')."""
    if s is None or s.empty:
        return None
    s = s.dropna()
    end = s.index[-1]
    this = s[(s.index.year == end.year) & (s.index <= end)]
    before = s[(s.index.year == end.year - 1) & (s.index.month <= end.month)]
    if len(this) != end.month or len(before) != end.month:
        return None
    return float(this.sum() / before.sum() * 100 - 100)


def twelve_month_sum(s: pd.Series) -> pd.Series:
    """Rolling sum of 12 consecutive months (a missing month leaves a gap rather than a short sum)."""
    s = s.dropna().sort_index()
    s = s.reindex(pd.date_range(s.index[0], s.index[-1], freq="MS"))
    return s.rolling(12).sum().dropna()


def tourism_section(d: Data, f: F):
    """Turismo: overnight stays (the last 12 months as the level, each month against a year earlier as the change) and
    the room occupancy rate."""
    from chilelatido.site.sections import Section

    t = f.t
    stays, arrivals, occupancy = d("tourism_overnight_stays"), d("tourism_arrivals"), d("tourism_room_occupancy")
    if stays is None or len(stays) < 25:
        return None
    total = twelve_month_sum(stays)
    monthly = year_change(stays, "MONTHLY")
    yearly = year_change(total, "MONTHLY")
    when, count = last(stays)
    _, change = last(monthly)
    t_when, t_value = last(total)
    year = stays[stays.index.year == PRE_PANDEMIC]
    base = float(year.sum()) if len(year) == 12 else None
    millions = lambda v, n=2: f.num(v / 1e6, n)  # noqa: E731
    reading = t(f"En {f.period(when, 'MONTHLY')}, hubo {millions(count)} millones de pernoctaciones en establecimientos de "
                f"alojamiento turístico, {f.pct(abs(change))} {'más' if change >= 0 else 'menos'} que un año antes.",
                f"In {f.period(when, 'MONTHLY')} there were {millions(count)} million overnight stays in tourist "
                f"accommodation, {f.pct(abs(change))} {'more' if change >= 0 else 'fewer'} than a year earlier.")
    if base is not None and t_when == when:
        reading += t(f" En los últimos 12 meses sumaron {millions(t_value, 1)} millones, frente a {millions(base, 1)} millones "
                     f"en {PRE_PANDEMIC}, el año antes de la pandemia.",
                     f" Over the last 12 months they added up to {millions(t_value, 1)} million, against {millions(base, 1)} "
                     f"million in {PRE_PANDEMIC}, the year before the pandemic.")
    level = chart(f, "chart-tourism-level", t("Pernoctaciones en los últimos 12 meses, millones",
                                             "Overnight stays in the last 12 months, millions"),
                  [(t("Pernoctaciones", "Overnight stays"), total / 1e6, 1)], since="2017-06-01", unit="", decimals=1)
    change_chart = chart(f, "chart-tourism", t("Pernoctaciones, variación en 12 meses, %", "Overnight stays, 12-month change, %"),
                         [(t("Mes frente al mismo mes de un año antes", "Month against the same month a year earlier"),
                           monthly, 1, "bars"),
                          (t("Últimos 12 meses frente a los 12 anteriores", "Last 12 months against the 12 before"), yearly, 2)],
                         since="2022-01-01", signed=True, rows=24)
    panels = [Panel(
        t("Pernoctaciones", "Overnight stays"), reading, [level_change(f, level, change_chart)],
        t("Encuesta Mensual de Alojamiento Turístico (EMAT) del INE: noches que pasaron los pasajeros, residentes y "
          "extranjeros, en hoteles y otros establecimientos de alojamiento turístico formales. Desde julio de 2016, con la "
          "muestra actualizada en 2017. Se publica al comienzo del segundo mes siguiente.",
          "INE's monthly survey of tourist accommodation (EMAT): nights spent by guests, residents and foreigners, in hotels "
          "and other formal tourist accommodation. Since July 2016, with the sample updated in 2017. Published early in the "
          "second month after."),
    )]
    if occupancy is not None and when in occupancy.index:
        rate = float(occupancy[when])
        before = occupancy.get(when - pd.DateOffset(years=1))
        occupancy_12 = occupancy.dropna().rolling(12).mean().dropna()
        a_when, a_change = last(year_change(arrivals, "MONTHLY")) if arrivals is not None else (None, float("nan"))
        arrivals_es = arrivals_en = ""
        if a_when == when:
            arrivals_es = (f" Las llegadas de pasajeros {'subieron' if a_change >= 0 else 'cayeron'} {f.pct(abs(a_change))} "
                           f"en 12 meses.")
            arrivals_en = f" Guest arrivals {'rose' if a_change >= 0 else 'fell'} {f.pct(abs(a_change))} over 12 months."
        before_es = f", frente a {f.pct(float(before))} un año antes" if before is not None else ""
        before_en = f", against {f.pct(float(before))} a year earlier" if before is not None else ""
        panels.append(Panel(
            t("Llegadas y ocupación", "Arrivals and occupancy"),
            t(f"En {f.period(when, 'MONTHLY')}, se ocupó {f.pct(rate)} de las habitaciones disponibles{before_es}. En promedio, "
              f"en los últimos 12 meses se ocupó {f.pct(last(occupancy_12)[1])}.{arrivals_es}",
              f"In {f.period(when, 'MONTHLY')}, {f.pct(rate)} of the rooms available were occupied{before_en}. On average, "
              f"{f.pct(last(occupancy_12)[1])} were occupied in the last 12 months.{arrivals_en}"),
            [chart(f, "chart-tourism-occupancy", t("Tasa de ocupación de habitaciones, %", "Room occupancy rate, %"),
                   [(t("Mensual", "Monthly"), occupancy, 1), (t("Promedio de 12 meses", "12-month average"), occupancy_12, 2)],
                   since="2017-06-01", rows=24)],
            t("Habitaciones ocupadas sobre habitaciones disponibles, cada mes. La ocupación sube en el verano y en las "
              "vacaciones de invierno.",
              "Rooms occupied over rooms available, each month. Occupancy rises in the summer and in the winter holidays."),
        ))
    return Section("turismo", t("Turismo", "Tourism"), t(
        "Cuántas noches pasan residentes y extranjeros en hoteles y otros alojamientos turísticos, según la encuesta "
        "mensual del INE.",
        "How many nights residents and foreigners spend in hotels and other tourist accommodation, according to INE's "
        "monthly survey."), panels)


def consumption_rows(d: Data, f: F) -> list[Row]:
    """Rows for the Actividad page's latest-readings table: supermarket sales and overnight stays."""
    t = f.t
    rows = []
    if d("supermarket_sales_real") is not None:
        rows.append(_row_growth(d, f, "supermarket_sales_real", t("Ventas de supermercados (ISUP), variación en 12 meses",
                                                                   "Supermarket sales (ISUP), 12-month change"),
                                note=t("a precios constantes", "at constant prices"),
                                sa_mom_key="supermarket_sales_real_sa"))
    if d("tourism_overnight_stays") is not None:
        rows.append(_row_growth(d, f, "tourism_overnight_stays", t("Pernoctaciones en alojamiento turístico, variación en "
                                                                    "12 meses",
                                                                    "Overnight stays in tourist accommodation, 12-month change"),
                                note=t("INE, EMAT", "INE, EMAT")))
    return rows
