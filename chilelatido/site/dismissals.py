"""Empleo, Empleo formal: termination notices from the Dirección del Trabajo (chilelatido.dt, data/dt/dismissals.csv),
the workers named in notices for the firm's needs (art. 161 inc. 1 of the Labor Code) and for any cause each month,
with the 12-month changes the DT prints in its reports."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart, level_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel

COLUMNS = ("total", "art161", "total_yoy", "art161_yoy")


def read_dismissals(d: Data) -> pd.DataFrame | None:
    path = d.root.parent / "dt" / "dismissals.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    if frame.empty or not set(COLUMNS) <= set(frame.columns):
        return None
    return frame.reindex(pd.date_range(frame.index.min(), frame.index.max(), freq="MS"))


def twelve_month_sums(s: pd.Series) -> pd.Series:
    """Sums over twelve consecutive months (NaN when one is missing)."""
    return s.rolling(12, min_periods=12).sum()


def dismissals_panel(d: Data, f: F) -> Panel | None:
    t = f.t
    frame = read_dismissals(d)
    if frame is None:
        return None
    known = frame.dropna(subset=["art161"])
    if known.empty:
        return None
    when, row = known.index[-1], known.iloc[-1]
    month = f.period(when, "MONTHLY")
    reading = t(
        f"En {month}, los empleadores registraron cartas de aviso de despido por necesidades de la empresa para "
        f"{f.num(row['art161'], 0)} trabajadores, {f.pct(row['art161_yoy'], 1, signed=True)} frente al mismo mes del "
        f"año anterior. Con todas las causales, las cartas nombraron a {f.num(row['total'], 0)} trabajadores "
        f"({f.pct(row['total_yoy'], 1, signed=True)}).",
        f"In {month}, employers registered notices of dismissal for the firm's needs for {f.num(row['art161'], 0)} "
        f"workers, {f.pct(row['art161_yoy'], 1, signed=True)} on the same month a year earlier. Counting every cause, "
        f"the notices named {f.num(row['total'], 0)} workers ({f.pct(row['total_yoy'], 1, signed=True)}).")
    sums = twelve_month_sums(frame["art161"])
    now, before = sums.get(when), sums.get(when - pd.DateOffset(months=12))
    if _ok(now) and _ok(before) and before:
        change = (now / before - 1) * 100
        reading += " " + t(
            f"En los 12 meses a {month} sumaron {f.num(now, 0)}, {f.pct(change, 1, signed=True)} frente a los 12 "
            f"anteriores.",
            f"Over the 12 months to {month} they added up to {f.num(now, 0)}, {f.pct(change, 1, signed=True)} on the "
            f"12 before.")
    average = frame["art161"].rolling(12, min_periods=12).mean()
    levels = chart(f, "chart-dismissals-level", t("Trabajadores en cartas de despido por necesidades de la empresa, miles",
                                                  "Workers in notices of dismissal for the firm's needs, thousands"),
                   [(t("Cada mes", "Each month"), frame["art161"] / 1e3, 1),
                    (t("Promedio de 12 meses", "12-month average"), average / 1e3, 2)],
                   since=f"{frame.index[0].year}-01-01", unit="", decimals=1)
    changes = chart(f, "chart-dismissals", t("Trabajadores en cartas de despido, variación en 12 meses, %",
                                             "Workers in dismissal notices, 12-month change, %"),
                    [(t("Necesidades de la empresa", "Firm's needs"), frame["art161_yoy"], 1),
                     (t("Todas las causales", "Every cause"), frame["total_yoy"], 2)],
                    since=f"{frame.index[0].year}-01-01", signed=True, decimals=1)
    return Panel(
        t("Cartas de despido", "Dismissal notices"), reading, [level_change(f, levels, changes, default="change")],
        t("Dirección del Trabajo, informe mensual de cartas de aviso de término de contrato. Necesidades de la empresa: "
          "artículo 161, inciso primero, del Código del Trabajo. Cada trabajador cuenta una vez por empleador y mes. Las "
          "cartas se fechan por el mes en que el empleador las registra, no por el término del contrato, y no son cifras "
          "de desempleo: una carta no siempre termina en un despido. La DT las publica dos o tres meses después del mes. "
          "Variaciones en 12 meses: las que imprime la DT.",
          "Dirección del Trabajo, monthly report on termination notices. Firm's needs: article 161, first paragraph, of "
          "the Labor Code. Each worker counts once per employer and month. Notices are dated by the month the employer "
          "registers them, not by the end of the contract, and they are not unemployment figures: a notice does not "
          "always end in a dismissal. The DT publishes them two to three months after the month. 12-month changes: as "
          "the DT prints them."))
