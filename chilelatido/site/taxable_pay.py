"""Taxable pay of unemployment-insurance contributors on Empleo, Salarios: the Superintendencia de Pensiones' average
and median monthly pay (data/sp/pay.csv, chilelatido.sp.read_pay), a second wage measure next to INE's index, from
administrative records of every private employee with a contract rather than a survey of firms."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, last
from chilelatido.site.home import Panel


def pay_table(d: Data) -> pd.DataFrame | None:
    path = d.root.parent / "sp" / "pay.csv"
    if not path.exists():
        return None
    table = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    return table if not table.empty else None


def taxable_pay_panels(d: Data, f: F) -> list[Panel]:
    """Taxable pay against INE's wage index, and women's median against men's, or [] without the file."""
    panel = taxable_pay_panel(d, f)
    gap = pay_gap_panel(d, f)
    return [p for p in (panel, gap) if p is not None]


def taxable_pay_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    pay = pay_table(d)
    if pay is None or not {"avg_total", "med_total", "med_men", "med_women"} <= set(pay.columns):
        return None
    median, average = pay["med_total"].dropna(), pay["avg_total"].dropna()
    if len(median) < 25:
        return None
    med_yoy, avg_yoy = year_change(median, "MONTHLY"), year_change(average, "MONTHLY")
    when, med_change = last(med_yoy)
    lines = [(t("Mediana (Superintendencia de Pensiones)", "Median (Superintendencia de Pensiones)"), med_yoy, 1),
             (t("Promedio (Superintendencia de Pensiones)", "Average (Superintendencia de Pensiones)"), avg_yoy, 2)]
    ir = d("wages_ir")
    ir_text = ""
    if ir is not None:
        ir_yoy = year_change(ir, "MONTHLY")
        ir_yoy = ir_yoy[ir_yoy.index <= when]  # the same months as the Superintendencia's figures
        lines.append((t("Índice de remuneraciones del INE", "INE's wage index"), ir_yoy, 3))
        if when in ir_yoy.index:
            ir_text = t(f" En el mismo mes, el índice de remuneraciones del INE subió {f.pct(float(ir_yoy[when]))} en 12 meses.",
                        f" In the same month, INE's wage index rose {f.pct(float(ir_yoy[when]))} over 12 months.")

    def pesos(v: float) -> str:
        return t("$" + f.num(v, 0), f.num(v, 0) + " pesos")

    avg_change = float(avg_yoy[when]) if when in avg_yoy.index else float("nan")
    reading = t(
        f"En {f.period(when, 'MONTHLY')}, la remuneración imponible mediana de los cotizantes del seguro de cesantía fue "
        f"{pesos(float(median[when]))} al mes, {f.pct(abs(med_change))} {'más' if med_change >= 0 else 'menos'} que un año "
        f"antes. La promedio, {pesos(float(average[when]))} ({f.pct(avg_change, signed=True)}).",
        f"In {f.period(when, 'MONTHLY')}, the median taxable pay of unemployment-insurance contributors was "
        f"{pesos(float(median[when]))} a month, {f.pct(abs(med_change))} {'more' if med_change >= 0 else 'less'} than a year "
        f"earlier. The average, {pesos(float(average[when]))} ({f.pct(avg_change, signed=True)}).") + ir_text
    charts = [chart(f, "chart-taxable-pay", t("Remuneración mensual, variación en 12 meses, %", "Monthly pay, 12-month change, %"),
                    lines, since="2016-01-01", start="2016-01-01", signed=True)]
    return Panel(
        t("Remuneración imponible", "Taxable pay"), reading, charts,
        t("Superintendencia de Pensiones: remuneración imponible de los asalariados privados con contrato que cotizan en el "
          "seguro de cesantía, por mes de devengamiento, en pesos de cada mes. Es un registro administrativo: cambia "
          "también con quiénes tienen empleo, y la remuneración imponible tiene un tope. El índice del INE viene de una "
          "encuesta a empresas y mantiene fijas sus ponderaciones. Sube en septiembre y diciembre con los aguinaldos. En 2020 y 2021 incluye a los "
          "beneficiarios de la Ley de Protección del Empleo. Se publica con unos siete meses de rezago.",
          "Superintendencia de Pensiones: taxable pay of private employees with a contract who pay into the unemployment "
          "insurance, by month of accrual, in pesos of each month. It is an administrative record: it also moves with who "
          "has a job, and taxable pay is capped. INE's index comes from a survey of firms and keeps its weights fixed. "
          "It rises in September "
          "and December with bonuses. In 2020 and 2021 it includes those covered by the Employment Protection Law. "
          "Published about seven months after the month."),
    )


def pay_gap_panel(d: Data, f: F) -> Panel | None:
    """Women's median taxable pay as a share of men's, monthly and as a 12-month average."""
    t = f.t
    pay = pay_table(d)
    if pay is None or not {"med_men", "med_women"} <= set(pay.columns):
        return None
    ratio = (pay["med_women"] / pay["med_men"] * 100).dropna()
    ratio_12 = ratio.rolling(12).mean().dropna()
    if len(ratio_12) < 13:
        return None
    when = ratio.index[-1]
    before = ratio_12.get(ratio_12.index[-1] - pd.DateOffset(years=1))
    before_es = f", frente a {f.pct(float(before))} un año antes" if before is not None else ""
    before_en = f", against {f.pct(float(before))} a year earlier" if before is not None else ""
    return Panel(
        t("Mujeres y hombres", "Women and men"),
        t(f"En {f.period(when, 'MONTHLY')}, la remuneración imponible mediana de las mujeres equivalía a "
          f"{f.pct(float(ratio[when]))} de la de los hombres. En promedio, en los últimos 12 meses fue "
          f"{f.pct(float(ratio_12.iloc[-1]))}{before_es}.",
          f"In {f.period(when, 'MONTHLY')}, women's median taxable pay was {f.pct(float(ratio[when]))} of men's. On average "
          f"over the last 12 months it was {f.pct(float(ratio_12.iloc[-1]))}{before_en}."),
        [chart(f, "chart-pay-gap", t("Remuneración imponible mediana de las mujeres, % de la de los hombres",
                                     "Women's median taxable pay, % of men's"),
               [(t("Mensual", "Monthly"), ratio, 1), (t("Promedio de 12 meses", "12-month average"), ratio_12, 2)],
               since="2015-01-01", start="2015-01-01")],
        t("Medianas de la Superintendencia de Pensiones, asalariados privados con contrato. La diferencia refleja también "
          "distintas horas, ocupaciones y sectores: no compara el mismo trabajo.",
          "Medians from the Superintendencia de Pensiones, private employees with a contract. The difference also reflects "
          "different hours, occupations and sectors: it does not compare the same work."),
    )
