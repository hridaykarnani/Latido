"""Mercados, Tasas largas: the 10-year yield in pesos split into its parts, a house measure from the plan.

- Parts: the 10-year yield in pesos (BCP/BTP, `bcp_10y`) is the 10-year yield in UF (BCU/BTU, `bcu_10y`, a real
  yield) plus inflation compensation, the difference between the two. Both are the Banco Central's daily averages of
  secondary-market trades, so a day counts only when both traded.
- Against the United States: the 10-year yield in pesos minus the 10-year Treasury yield (FRED DGS10, public domain).
  The gap mixes expected depreciation of the peso, inflation differences and risk premia: it is a comparison, not a
  measure of risk.
- The latest reading and its change over a year use the last day all three yields share and the last such day a year
  earlier or before, so the parts add up exactly in both panels.
- The UF follows the CPI with a lag of about a month and a half. At ten years that moves the compensation by a few
  basis points, so it is not corrected (the note on Inflación, Expectativas says so for the two-year swap).

measures/long_rates rebuilds the latest values independently.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from chilelatido.site.charts import Switch, chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section


@dataclass
class LongRates:
    when: pd.Timestamp  # the last day the three yields share
    ago: pd.Timestamp  # the last such day a year earlier or before
    nominal: float  # %
    real: float
    compensation: float
    us: float
    spread: float  # bp, the peso yield minus the Treasury yield
    change: dict  # bp over the year: nominal, real, compensation, us, spread
    parts: pd.DataFrame  # monthly averages over the days both Chilean yields traded: nominal, real, compensation
    gap: pd.Series  # monthly average of the gap to the Treasury, bp


def joint(*series: pd.Series | None) -> pd.DataFrame | None:
    if any(s is None for s in series):
        return None
    frame = pd.concat([s.dropna() for s in series], axis=1, join="inner").sort_index()
    return frame if len(frame) else None


def long_rates(d: Data) -> LongRates | None:
    nominal, real, us = d("bcp_10y"), d("bcu_10y"), d.fred("dgs10")
    all_three = joint(nominal, real, us)
    chile = joint(nominal, real)
    if all_three is None or chile is None:
        return None
    all_three.columns = ["nominal", "real", "us"]
    chile.columns = ["nominal", "real"]
    when = all_three.index[-1]
    before = all_three.loc[: when - pd.DateOffset(years=1)]
    if before.empty:
        return None
    now, then = all_three.iloc[-1], before.iloc[-1]

    def bp(after, earlier):
        return (after - earlier) * 100

    change = {"nominal": bp(now["nominal"], then["nominal"]), "real": bp(now["real"], then["real"]),
              "us": bp(now["us"], then["us"])}
    change["compensation"] = change["nominal"] - change["real"]
    change["spread"] = change["nominal"] - change["us"]
    chile["compensation"] = chile["nominal"] - chile["real"]
    parts = chile.resample("MS").mean().dropna()
    pair = joint(nominal, us)
    gap = ((pair.iloc[:, 0] - pair.iloc[:, 1]) * 100).resample("MS").mean().dropna()
    return LongRates(when, before.index[-1], float(now["nominal"]), float(now["real"]),
                     float(now["nominal"] - now["real"]), float(now["us"]),
                     float((now["nominal"] - now["us"]) * 100), {k: float(v) for k, v in change.items()}, parts, gap)


def long_rates_measures(d: Data) -> dict:
    """The latest values, for the replication check (measures/long_rates)."""
    r = long_rates(d)
    if r is None:
        return {}
    day = r.when.strftime("%Y-%m-%d")
    out = {"long_nominal_10y": r.nominal, "long_real_10y": r.real, "long_compensation_10y": r.compensation,
           "long_us_10y": r.us, "long_spread_us_bp": r.spread}
    out.update({f"long_change_{k}_bp": v for k, v in r.change.items()})
    return {k: {"date": day, "value": float(v)} for k, v in out.items()}


def long_rates_section(d: Data, f: F) -> Section | None:
    t = f.t
    r = long_rates(d)
    if r is None or not all(_ok(v) for v in (r.nominal, r.real, r.spread, *r.change.values())):
        return None
    day = f.day(r.when.date())
    up = r.change["nominal"] >= 0
    moved_es = f"{'subió' if up else 'bajó'} {f.num(abs(r.change['nominal']), 0)} pb"
    moved_en = f"{'rose' if up else 'fell'} {f.num(abs(r.change['nominal']), 0)} bp"
    since = r.when.year - 4  # the charts open on the last five years
    parts_panel = Panel(
        t("La tasa a 10 años, por partes", "The 10-year yield, in parts"),
        t(f"El {day}, la tasa en pesos a 10 años era {f.pct(r.nominal, 2)}: {f.pct(r.real, 2)} de tasa real (bonos en UF) "
          f"y {f.pct(r.compensation, 2)} de compensación inflacionaria. En un año {moved_es}: la tasa real aportó "
          f"{f.bp(r.change['real'])} y la compensación {f.bp(r.change['compensation'])}.",
          f"On {day}, the 10-year yield in pesos was {f.pct(r.nominal, 2)}: a real yield of {f.pct(r.real, 2)} (bonds in "
          f"UF) and inflation compensation of {f.pct(r.compensation, 2)}. Over a year it {moved_en}: the real yield "
          f"added {f.bp(r.change['real'])} and compensation {f.bp(r.change['compensation'])}."),
        [chart(f, "chart-10y-parts", t("Tasa en pesos a 10 años y sus partes, promedio mensual, %",
                                       "10-year yield in pesos and its parts, monthly average, %"),
               [(t("Tasa real (UF)", "Real yield (UF)"), r.parts["real"], 1, "stack"),
                (t("Compensación inflacionaria", "Inflation compensation"), r.parts["compensation"], 2, "stack"),
                (t("Tasa en pesos", "Yield in pesos"), r.parts["nominal"], 0, "total")],
               since=f"{since}-01-01", start="2005-01-01", decimals=2, rows=13)],
        t("BCP/BTP en pesos y BCU/BTU en UF a 10 años, promedio diario de transacciones del Banco Central, solo los días en "
          "que se transaron ambos. La compensación es la diferencia entre las dos tasas e incluye premios por plazo y "
          "liquidez. El rezago de la UF frente al IPC la mueve en pocos puntos básicos a este plazo.",
          "10-year BCP/BTP in pesos and BCU/BTU in UF, the Banco Central's daily average of trades, only on days when "
          "both traded. Compensation is the gap between the two and includes term and liquidity premia. The UF's lag "
          "behind the CPI moves it by a few basis points at this maturity."))
    above = r.spread >= 0
    from_us = r.change["us"]
    levels = chart(f, "chart-10y-us", t("Tasas a 10 años, %", "10-year yields, %"),
                   [(t("Chile, en pesos", "Chile, in pesos"), d("bcp_10y"), 1),
                    (t("Estados Unidos, Tesoro", "United States, Treasury"), d.fred("dgs10"), 2)],
                   since=f"{since}-01-01", start="2005-01-01", xfmt="day", frequency="DAILY", decimals=2)
    spread = chart(f, "chart-10y-us-gap", t("Tasa chilena menos la de Estados Unidos, promedio mensual, pb",
                                            "Chilean yield minus the US yield, monthly average, bp"),
                   [(t("Diferencia", "Gap"), r.gap, 1)], since=f"{since}-01-01", start="2005-01-01", decimals=0,
                   unit=t(" pb", " bp"), refs=[{"name": "", "value": 0}])
    us_panel = Panel(
        t("Frente al Tesoro de Estados Unidos", "Against the US Treasury"),
        t(f"La tasa chilena a 10 años {'superaba' if above else 'estaba bajo'} la del Tesoro de Estados Unidos "
          f"({f.pct(r.us, 2)}) {'en' if above else 'por'} {f.num(abs(r.spread), 0)} pb, frente a "
          f"{f.num(r.spread - r.change['spread'], 0)} pb un año antes. De su {'alza' if up else 'baja'} de "
          f"{f.num(abs(r.change['nominal']), 0)} pb en un año, la tasa estadounidense aportó {f.bp(from_us)} y la "
          f"diferencia {f.bp(r.change['spread'])}.",
          f"The Chilean 10-year yield was {f.num(abs(r.spread), 0)} bp {'above' if above else 'below'} the US Treasury's "
          f"({f.pct(r.us, 2)}), against {f.num(r.spread - r.change['spread'], 0)} bp a year earlier. Of its "
          f"{f.num(abs(r.change['nominal']), 0)} bp {'rise' if up else 'fall'} over the year, the US yield accounted "
          f"for {f.bp(from_us)} and the gap for {f.bp(r.change['spread'])}."),
        [Switch([levels, spread], [t("Tasas", "Yields"), t("Diferencia", "Gap")], 0)],
        t("Tesoro: rendimiento a 10 años de la Reserva Federal (H.15), por medio de FRED. La diferencia mezcla la "
          "depreciación esperada del peso, la diferencia de inflación y premios por riesgo: es una comparación, no una "
          "medida de riesgo.",
          "Treasury: the Federal Reserve's 10-year yield (H.15), through FRED. The gap mixes the peso's expected "
          "depreciation, the inflation difference and risk premia: it is a comparison, not a measure of risk."))
    return Section("tasas-largas", t("Tasas largas", "Long rates"), t(
        "De qué se compone la tasa a 10 años y cómo se compara con la de Estados Unidos.",
        "What the 10-year yield is made of and how it compares with the US one."), [parts_panel, us_panel])
