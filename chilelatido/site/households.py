"""Households on the Actividad page: real disposable income, saving and debt, from the Banco Central's national
accounts by institutional sector (households and non-profit institutions serving them), in the spirit of
Econvitals' real disposable income and saving rate."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, last
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section


def real_income_growth(income: pd.Series | None, deflator: pd.Series | None) -> pd.Series:
    """Household disposable income over the last four quarters, deflated quarter by quarter with the private
    consumption deflator, against the four quarters before, %."""
    if income is None or deflator is None:
        return pd.Series(dtype=float)
    real = (income / deflator).dropna().sort_index()
    if len(real) < 8:
        return pd.Series(dtype=float)
    real = real.asfreq("QS")
    summed = real.rolling(4).sum()
    return (summed / summed.shift(4) * 100 - 100).dropna()


def households_section(d: Data, f: F) -> Section | None:
    t = f.t
    growth = real_income_growth(d("hh_disposable_income"), d("consumption_deflator"))
    saving, debt = d("hh_saving_rate"), d("hh_debt_income")
    if growth.empty or saving is None or debt is None:
        return None
    panels = []
    when, value = last(growth)
    s_when, s_value = last(saving)
    quarter = f.period(when, "QUARTERLY")
    saving_before = saving.get(s_when - pd.DateOffset(years=1))
    saving_change_es = saving_change_en = ""
    if saving_before is not None:
        saving_change_es = f" ({f.pp(s_value - saving_before)} en un año)"
        saving_change_en = f" ({f.pp(s_value - saving_before)} in a year)"
    panels.append(Panel(
        t("Ingreso y ahorro", "Income and saving"),
        t(f"En los cuatro trimestres hasta el {quarter}, el ingreso disponible de los hogares {'creció' if value >= 0 else 'cayó'} "
          f"{f.pct(abs(value), 1)} descontada la inflación del consumo. Ahorraron {f.pct(s_value, 1)} de ese ingreso"
          f"{saving_change_es}.",
          f"In the four quarters to {quarter}, households' disposable income {'grew' if value >= 0 else 'fell'} "
          f"{f.pct(abs(value), 1)} after consumer price inflation. They saved {f.pct(s_value, 1)} of that income"
          f"{saving_change_en}."),
        [chart(f, "chart-household-income", t("Ingreso disponible real de los hogares, cuatro trimestres frente a los cuatro "
                                              "anteriores, %",
                                              "Households' real disposable income, four quarters against the four before, %"),
               [(t("Ingreso disponible real", "Real disposable income"), growth, 1)], since="2015-01-01", xfmt="quarter",
               frequency="QUARTERLY", rows=8, fmt=lambda x: f.pct(x, 1, True), refs=[{"name": "", "value": 0}]),
         chart(f, "chart-household-saving", t("Ahorro bruto, % del ingreso disponible, promedio de cuatro trimestres",
                                              "Gross saving, % of disposable income, four-quarter average"),
               [(t("Tasa de ahorro", "Saving rate"), saving, 2)], since="2015-01-01", xfmt="quarter",
               frequency="QUARTERLY", rows=8)],
        t("Hogares e instituciones privadas sin fines de lucro. Ingreso disponible bruto nominal del Banco Central, dividido "
          "por el deflactor del consumo privado. La tasa de ahorro es la que publica el Banco Central (promedio móvil anual).",
          "Households and non-profit institutions serving households. The Banco Central's nominal gross disposable income, "
          "divided by the private consumption deflator. The saving rate is the one the Banco Central publishes (annual "
          "moving average)."),
    ))
    d_when, d_value = last(debt)
    parts = [(d(k), es, en) for k, es, en in (("hh_debt_mortgage_income", "hipotecaria bancaria", "bank mortgages"),
                                               ("hh_debt_consumer_income", "consumo bancario", "bank consumer loans"),
                                               ("hh_debt_nonbank_income", "no bancaria", "non-bank"))]
    present = [(s, es, en) for s, es, en in parts if s is not None and d_when in s.index]
    split_es = ", ".join(f"{es} {f.pct(float(s[d_when]), 1)}" for s, es, _ in present)
    split_en = ", ".join(f"{en} {f.pct(float(s[d_when]), 1)}" for s, _, en in present)
    before = debt.get(d_when - pd.DateOffset(years=1))
    before_es = f", frente a {f.pct(float(before), 1)} un año antes" if before is not None else ""
    before_en = f", against {f.pct(float(before), 1)} a year earlier" if before is not None else ""
    lines = [(t("Deuda total", "Total debt"), debt, 1)] + [
        (t(es.capitalize(), en.capitalize()), s, i + 2) for i, (s, es, en) in enumerate(present)]
    panels.append(Panel(
        t("Deuda de los hogares", "Household debt"),
        t(f"En el {f.period(d_when, 'QUARTERLY')}, la deuda de los hogares equivalía a {f.pct(d_value, 1)} de su ingreso "
          f"disponible anual{before_es}" + (f" ({split_es})." if split_es else "."),
          f"In {f.period(d_when, 'QUARTERLY')}, household debt was {f.pct(d_value, 1)} of annual disposable income"
          f"{before_en}" + (f" ({split_en})." if split_en else ".")),
        [chart(f, "chart-household-debt", t("Deuda de los hogares, % del ingreso disponible", "Household debt, % of disposable income"),
               lines, since="2010-01-01", xfmt="quarter", frequency="QUARTERLY", rows=8)],
        t("Banco Central de Chile, cuentas nacionales por sector institucional: deuda al cierre del trimestre sobre el "
          "ingreso disponible de los últimos cuatro trimestres. Se publica unos tres meses después de cada trimestre.",
          "Banco Central de Chile, national accounts by institutional sector: debt at the end of the quarter over disposable "
          "income in the last four quarters. Published about three months after each quarter."),
    ))
    return Section("hogares", t("Hogares", "Households"), t(
        "Cuánto ganan, ahorran y deben los hogares, según las cuentas nacionales por sector institucional.",
        "What households earn, save and owe, according to the national accounts by institutional sector."), panels)
