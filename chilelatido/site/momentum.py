"""Inflación, IPC y subyacente: the recent pace of prices, the last three months against the three before, seasonally
adjusted (chilelatido.seasonal) and at an annual rate, for the CPI excluding volatile items and its services and
goods (the Banco Central's 2023-basket splice)."""

from __future__ import annotations

import pandas as pd

from chilelatido.seasonal import adjust, annualized
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok

MEASURES = [  # registry key, slot, Spanish, English
    ("cpi_core_sv", 1, "IPC sin volátiles", "CPI excluding volatile items"),
    ("cpi_services_sv_index", 2, "Servicios sin volátiles", "Services excluding volatile items"),
    ("cpi_goods_sv_index", 3, "Bienes sin volátiles", "Goods excluding volatile items"),
]


def paces(d: Data) -> dict[str, pd.Series]:
    """Each measure's 3-month annualized change, seasonally adjusted, by month."""
    out = {}
    for key, *_ in MEASURES:
        pace = annualized(adjust(d(key)))
        if pace is not None and not pace.empty:
            out[key] = pace
    return out


def core_pace(d: Data) -> tuple[pd.Timestamp | None, float]:
    pace = paces(d).get("cpi_core_sv")
    if pace is None or pace.empty:
        return None, float("nan")
    return pace.index[-1], float(pace.iloc[-1])


def pace_sentence(d: Data, f: F) -> str:
    """One sentence for the front page's inflation question."""
    when, value = core_pace(d)
    if when is None or not _ok(value):
        return ""
    return f.t(f" Desestacionalizado, el IPC sin volátiles subió a un ritmo anualizado de {f.pct(value)} en los tres meses "
               f"a {f.period(when, 'MONTHLY')}.",
               f" Seasonally adjusted, core prices (excluding volatile items) rose at an annualized {f.pct(value)} in the "
               f"three months to {f.period(when, 'MONTHLY')}.")


def momentum_panel(d: Data, f: F):
    from chilelatido.site.charts import chart
    from chilelatido.site.home import Panel

    t = f.t
    found = paces(d)
    if "cpi_core_sv" not in found:
        return None
    core = found["cpi_core_sv"]
    when, now = core.index[-1], float(core.iloc[-1])
    before = core.get(when - pd.DateOffset(months=3), float("nan"))
    services = found.get("cpi_services_sv_index")
    goods = found.get("cpi_goods_sv_index")
    s_now = float(services.get(when, float("nan"))) if services is not None else float("nan")
    g_now = float(goods.get(when, float("nan"))) if goods is not None else float("nan")
    month = f.period(when, "MONTHLY")
    reading = t(
        f"En los tres meses a {month}, el IPC sin volátiles subió a un ritmo anualizado de {f.pct(now)}, desestacionalizado "
        f"({f.pct(before)} en los tres meses anteriores): los servicios a {f.pct(s_now)} y los bienes a {f.pct(g_now)}. La meta "
        f"es 3% al año.",
        f"In the three months to {month}, core prices (excluding volatile items) rose at an annualized {f.pct(now)}, "
        f"seasonally adjusted ({f.pct(before)} in the three months before): services at {f.pct(s_now)} and goods at "
        f"{f.pct(g_now)}. The target is 3% a year.")
    lines = [(t(es, en), found.get(key), slot) for key, slot, es, en in MEASURES if key in found]
    return Panel(
        t("Ritmo de los últimos tres meses", "The last three months' pace"), reading,
        [chart(f, "chart-inflation-pace", t("Últimos 3 meses frente a los 3 anteriores, desestacionalizado, anualizado, %",
                                            "Last 3 months against the 3 before, seasonally adjusted, annualized, %"),
               lines, since="2018-01-01", start="2006-01-01", refs=[{"name": t("Meta", "Target"), "value": 3}])],
        t("Empalme de la canasta 2023 del Banco Central. Ajuste estacional propio (STL robusto sobre el logaritmo del "
          "índice. Ni el INE ni el Banco Central publican un IPC desestacionalizado en la BDE): los últimos meses se revisan "
          "con cada dato nuevo. Métodos explica el cálculo.",
          "The Banco Central's 2023-basket splice. House seasonal adjustment (robust STL on the log of the index. Neither "
          "INE nor the Banco Central publishes a seasonally adjusted CPI in the BDE): the latest months are revised with "
          "each new reading. Methods explains the calculation."),
    )
