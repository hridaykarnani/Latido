"""Confidence surveys: firms (IMCE, ICARE and Universidad Adolfo Ibáñez) and consumers (IPEC, GfK Adimark),
both republished in the BDE. Diffusion indices from 0 to 100: above 50, optimistic answers outnumber
pessimistic ones. Also the IMCE's question on the inflation firms expect over the next 12 months.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok, last
from chilelatido.site.home import Panel, Row
from chilelatido.site.sections import Section

SECTORS = [
    ("imce_commerce", "Comercio", "Commerce"),
    ("imce_industry", "Industria", "Manufacturing"),
    ("imce_construction", "Construcción", "Construction"),
    ("imce_mining", "Minería", "Mining"),
]
NEUTRAL = 50


def year_change(s: pd.Series, when) -> float:
    return float(s[when] - s.get(when - pd.DateOffset(months=12), float("nan")))


def confidence_section(d: Data, f: F) -> Section | None:
    t = f.t
    imce, nonmining, ipec = d("imce"), d("imce_nonmining"), d("ipec")
    panels = []
    neutral = [{"name": t("Neutral", "Neutral"), "value": NEUTRAL}]
    if imce is not None and len(imce) > 12:
        when, value = last(imce)
        _, nm = last(nonmining)
        sectors = [(t(es, en), d(key)) for key, es, en in SECTORS if d(key) is not None]
        current = [(name, float(s[when])) for name, s in sectors if when in s.index and _ok(s[when])]
        extremes = ""
        if len(current) > 1:
            hi, lo = max(current, key=lambda x: x[1]), min(current, key=lambda x: x[1])
            extremes = t(f" Entre los sectores, el índice más alto fue el de {hi[0].lower()} ({f.num(hi[1])}) y el más bajo, el de "
                         f"{lo[0].lower()} ({f.num(lo[1])}).",
                         f" Among sectors, {hi[0].lower()} had the highest reading ({f.num(hi[1])}) and {lo[0].lower()} the "
                         f"lowest ({f.num(lo[1])}).")
        side = t("sobre", "above") if value > NEUTRAL else t("bajo", "below")
        panels.append(Panel(
            t("Confianza empresarial", "Business confidence"),
            t(f"En {f.period(when, 'MONTHLY')}, el Indicador Mensual de Confianza Empresarial (IMCE) marcó {f.num(value)} puntos, "
              f"{side} el nivel neutral de 50 ({f.updown(year_change(imce, when))} respecto de un año antes); sin minería, "
              f"{f.num(nm)}.",
              f"In {f.period(when, 'MONTHLY')}, the monthly business confidence indicator (IMCE) stood at {f.num(value)} points, "
              f"{side} the neutral level of 50 ({f.updown(year_change(imce, when))} from a year earlier); excluding mining, "
              f"{f.num(nm)}.") + extremes,
            [chart(f, "chart-imce", t("IMCE, puntos (50 = neutral)", "IMCE, points (50 = neutral)"),
                   [(t("Total", "Total"), imce, 1), (t("Sin minería", "Excluding mining"), nonmining, 2)],
                   since="2018-01-01", unit="", refs=neutral),
             chart(f, "chart-imce-sectors", t("IMCE por sector, puntos", "IMCE by sector, points"),
                   [(name, s, i + 1) for i, (name, s) in enumerate(sectors)], since="2018-01-01", unit="", refs=neutral)],
            t("Encuesta mensual a empresas de ICARE y la Universidad Adolfo Ibáñez, que la BDE del Banco Central reproduce. "
              "Sobre 50, las respuestas optimistas superan a las pesimistas.",
              "A monthly survey of firms by ICARE and Universidad Adolfo Ibáñez, republished in the Banco Central's BDE. Above "
              "50, optimistic answers outnumber pessimistic ones."),
        ))
    if ipec is not None and len(ipec) > 12:
        when, value = last(ipec)
        panels.append(Panel(
            t("Percepción de los consumidores", "Consumer perceptions"),
            t(f"El Índice de Percepción de la Economía (IPEC) de GfK Adimark marcó {f.num(value)} puntos en "
              f"{f.period(when, 'MONTHLY')}, {f.updown(year_change(ipec, when))} respecto de un año antes.",
              f"GfK Adimark's consumer perceptions index (IPEC) stood at {f.num(value)} points in {f.period(when, 'MONTHLY')}, "
              f"{f.updown(year_change(ipec, when))} from a year earlier."),
            [chart(f, "chart-ipec", t("IPEC, puntos (50 = neutral)", "IPEC, points (50 = neutral)"), [("IPEC", ipec, 1)],
                   since="2018-01-01", unit="", refs=neutral)],
            t("Publicado por GfK Adimark; la BDE del Banco Central lo reproduce.",
              "Published by GfK Adimark; the Banco Central's BDE republishes it."),
        ))
    if not panels:
        return None
    return Section("confianza", t("Confianza", "Confidence"), t(
        "Cómo ven la economía las empresas y los consumidores.", "How firms and consumers see the economy."), panels)


def firms_inflation_panel(d: Data, f: F) -> Panel | None:
    """The 12-month inflation that commerce and manufacturing firms expect (IMCE)."""
    t = f.t
    commerce, industry = d("imce_infl_commerce"), d("imce_infl_industry")
    if commerce is None or industry is None:
        return None
    when, c = last(commerce)
    _, i = last(industry)
    return Panel(
        t("Encuesta a empresas", "Firms' survey"),
        t(f"En la encuesta de {f.period(when, 'MONTHLY')}, las empresas del comercio esperan una inflación de {f.pct(c)} en "
          f"12 meses y las industriales, de {f.pct(i)}.",
          f"In the {f.period(when, 'MONTHLY')} survey, commerce firms expect inflation of {f.pct(c)} over 12 months and "
          f"manufacturers {f.pct(i)}."),
        [chart(f, "chart-firms-inflation", t("Inflación esperada a 12 meses, %", "Expected inflation over 12 months, %"),
               [(t("Comercio", "Commerce"), commerce, 1), (t("Industria", "Manufacturing"), industry, 2)],
               since="2019-01-01", refs=[{"name": t("Meta", "Target"), "value": 3}])],
        t("Pregunta del IMCE (ICARE y Universidad Adolfo Ibáñez) sobre la inflación de los próximos 12 meses, por sector; la BDE "
          "del Banco Central la reproduce.",
          "The IMCE's question (ICARE and Universidad Adolfo Ibáñez) on inflation over the next 12 months, by sector; the Banco "
          "Central's BDE republishes it."),
    )


def imce_row(d: Data, f: F) -> Row | None:
    from chilelatido.site.home import _row_level

    if d("imce") is None:
        return None
    return _row_level(d, f, "imce", f.t("Confianza empresarial (IMCE)", "Business confidence (IMCE)"), 1, unit="",
                      change="points", note="ICARE-UAI")
