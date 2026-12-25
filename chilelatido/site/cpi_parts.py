"""Contributions of the CPI's broad components to 12-month inflation, as in the Banco Central's IPoM charts: goods and
services without volatile items, volatile food, energy and the rest of the volatile items.

The inputs are the Banco Central's 2023-basket splice of the headline index and of the five components (BDE, G073
series). Within the life of one basket the CPI is a fixed-weight index, so the headline is a linear combination of
the component indices: I_t = sum_i a_i I_i,t. The coefficients a_i (the basket's weights, scaled by the splice) are
recovered from the published indices by least squares, separately for each basket, over its months and the December
before them (the link month, when the new basket takes over at the old one's level). How well that fits is the check:
the residual is a matter of the indices' rounding.

A component's contribution to the 12-month change at month t, from s = t - 12, is a_i (I_i,t - I_i,s) / I_s when both
months fall within one basket. When a basket change falls between them, the old basket's coefficients carry the change
up to the link month L and the new one's from there: [a_old,i (I_i,L - I_i,s) + a_new,i (I_i,t - I_i,L)] / I_s. Either
way the contributions add up to the headline's 12-month change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from chilelatido.site.data import Data

if TYPE_CHECKING:
    from chilelatido.site.fmt import F
    from chilelatido.site.home import Panel

HEADLINE = "cpi_index_bcch"
COMPONENTS = [  # registry key, slot, Spanish, English, Spanish in a sentence, English in a sentence
    ("cpi_services_sv_index", 1, "Servicios sin volátiles", "Services excluding volatile items",
     "los servicios sin volátiles", "services excluding volatile items"),
    ("cpi_goods_sv_index", 2, "Bienes sin volátiles", "Goods excluding volatile items",
     "los bienes sin volátiles", "goods excluding volatile items"),
    ("cpi_food_volatile_index", 3, "Alimentos volátiles", "Volatile food", "los alimentos volátiles", "volatile food"),
    ("cpi_energy_volatile_index", 4, "Energía", "Energy", "la energía", "energy"),
    ("cpi_rest_volatile_index", 0, "Resto de volátiles", "Other volatile items",
     "el resto de los volátiles", "the other volatile items"),
]
# The December before each CPI basket took over (INE's bases 1998, 2008, 2013, 2018 and 2023).
LINKS = [pd.Timestamp(d) for d in ("1998-12-01", "2008-12-01", "2013-12-01", "2018-12-01", "2023-12-01")]
# Largest acceptable gap between the headline and the fitted combination, % of the headline. The 2023 basket fits to
# rounding (0.0003%); the Banco Central's back-casts of the older baskets fit to 0.03-0.04% (2008, 2013, 2018 baskets);
# the 1998 basket misses by 0.12% and is left out, so the contributions start in December 2009.
MAX_FIT_GAP = 0.05


def inputs(d: Data) -> pd.DataFrame | None:
    """The headline and component indices by month, columns HEADLINE and each component key."""
    keys = [HEADLINE] + [key for key, *_ in COMPONENTS]
    series = {key: d(key) for key in keys}
    if any(s is None or s.dropna().empty for s in series.values()):
        return None
    frame = pd.DataFrame(series).dropna().sort_index()
    return frame if not frame.empty else None


def basket_of(when: pd.Timestamp) -> int | None:
    """The basket a month's index belongs to: k for LINKS[k] < when <= LINKS[k + 1] (the last basket runs on)."""
    for k, link in enumerate(LINKS):
        nxt = LINKS[k + 1] if k + 1 < len(LINKS) else None
        if when > link and (nxt is None or when <= nxt):
            return k
    return None


def basket_weights(frame: pd.DataFrame) -> dict[int, tuple[np.ndarray, float]]:
    """For each basket with enough months, the coefficients on the components (least squares, no constant) over its
    link month and its own months, and the fit's largest gap as a share of the headline, in %."""
    keys = [key for key, *_ in COMPONENTS]
    out = {}
    for k, link in enumerate(LINKS):
        nxt = LINKS[k + 1] if k + 1 < len(LINKS) else frame.index.max()
        rows = frame[(frame.index >= link) & (frame.index <= nxt)]
        if len(rows) < 2 * len(keys) or link not in rows.index:
            continue
        x, y = rows[keys].to_numpy(float), rows[HEADLINE].to_numpy(float)
        coef, *_ = np.linalg.lstsq(x, y, rcond=None)
        gap = float(np.max(np.abs(x @ coef - y) / y) * 100)
        out[k] = (coef, gap)
    return out


def contributions(d: Data) -> pd.DataFrame | None:
    """Each component's contribution to 12-month inflation, in percentage points, plus "total" (their sum) and
    "headline" (the headline index's 12-month change), by month. Months whose baskets fit badly are left out."""
    frame = inputs(d)
    if frame is None:
        return None
    weights = basket_weights(frame)
    keys = [key for key, *_ in COMPONENTS]
    rows = {}
    for t in frame.index:
        s = t - pd.DateOffset(months=12)
        k = basket_of(t)
        if s not in frame.index or k is None or k not in weights or weights[k][1] > MAX_FIT_GAP:
            continue
        new, base = weights[k][0], frame.loc[s, HEADLINE]
        now, then = frame.loc[t, keys].to_numpy(float), frame.loc[s, keys].to_numpy(float)
        if s >= LINKS[k]:
            parts = new * (now - then) / base
        else:
            link = LINKS[k]
            if k - 1 not in weights or weights[k - 1][1] > MAX_FIT_GAP or link not in frame.index:
                continue
            at_link = frame.loc[link, keys].to_numpy(float)
            parts = (weights[k - 1][0] * (at_link - then) + new * (now - at_link)) / base
        rows[t] = list(parts * 100) + [float(np.sum(parts) * 100), (frame.loc[t, HEADLINE] / base - 1) * 100]
    if not rows:
        return None
    return pd.DataFrame.from_dict(rows, orient="index", columns=keys + ["total", "headline"]).sort_index()


def basket_shares(d: Data) -> dict[int, dict[str, float]]:
    """Each component's share of the headline in each basket's link month, %: the weights the fit implies."""
    frame = inputs(d)
    if frame is None:
        return {}
    keys = [key for key, *_ in COMPONENTS]
    out = {}
    for k, (coef, _) in basket_weights(frame).items():
        link = LINKS[k]
        values = coef * frame.loc[link, keys].to_numpy(float) / frame.loc[link, HEADLINE] * 100
        out[k] = dict(zip(keys, (float(v) for v in values)))
    return out


def cpi_parts_panel(d: Data, f: F) -> Panel | None:
    """The Componentes section's first panel: the five components' contributions as stacked bars, headline inflation
    as the line."""
    from chilelatido.site.home import Panel

    t = f.t
    parts = contributions(d)
    if parts is None or parts.empty:
        return None
    when = parts.index[-1]
    month = f.period(when, "MONTHLY")
    now = parts.loc[when]
    bits_es = [f"{es_in} ({f.pp(now[key])})" for key, _, _, _, es_in, _ in COMPONENTS]
    bits_en = [f"{en_in} ({f.pp(now[key])})" for key, _, _, _, _, en_in in COMPONENTS]
    reading = t(
        f"De los {f.pct(now['headline'])} de inflación en los 12 meses a {month}, aportaron {', '.join(bits_es[:-1])} y "
        f"{bits_es[-1]}.",
        f"Of the {f.pct(now['headline'])} of inflation in the 12 months to {month}, the contributions were: "
        f"{', '.join(bits_en[:-1])} and {bits_en[-1]}.")
    return Panel(
        t("Aportes a la inflación", "Contributions to inflation"), reading,
        [contribution_chart(f, parts, "chart-cpi-contributions")],
        t("Empalme de la canasta 2023 del Banco Central, desde 2009. Los pesos de cada canasta del INE (2008, 2013, 2018 y "
          "2023) se deducen de los propios índices, que dentro de una canasta suman el IPC. Al cambiar de canasta, el aporte "
          "se encadena en diciembre. Las barras apiladas suman la inflación (la línea): exactamente desde diciembre de 2024, "
          "y con una diferencia de menos de 0,1 pp antes. Métodos explica el cálculo.",
          "The Banco Central's 2023-basket splice, since 2009. Each INE basket's weights (2008, 2013, 2018 and 2023) are "
          "worked out from the indices themselves, which within a basket add up to the CPI. Across a basket change, the "
          "contribution is chained in December. The stacked bars add up to inflation (the line): exactly since December "
          "2024, and within 0.1 pp before. Methods explains the calculation."),
    )


def contribution_chart(f: F, parts: pd.DataFrame, cid: str):
    """The five components' contributions as stacked bars and the headline as the line, with the 3% target (the
    Inflación page and the front page's inflation question)."""
    from chilelatido.site.charts import chart

    t = f.t
    lines = [(t(es, en), parts[key], slot, "stack") for key, slot, es, en, _, _ in COMPONENTS]
    lines.append((t("IPC", "CPI"), parts["headline"], 0, "total"))
    return chart(f, cid, t("Inflación en 12 meses y aporte de cada componente, puntos porcentuales",
                           "12-month inflation and each component's contribution, percentage points"),
                 lines, since="2021-01-01", start="2009-01-01", unit=" pp", decimals=1, signed=True,
                 fmt=lambda v: f.pp(v), refs=[{"name": t("Meta", "Target"), "value": 3, "label": t("Meta 3%", "Target 3%")}])


VOLATILE = ["cpi_food_volatile_index", "cpi_energy_volatile_index", "cpi_rest_volatile_index"]


def volatile_sentence(f: F, parts: pd.DataFrame | None, when) -> str:
    """How much of the month's 12-month inflation the volatile prices carried, energy apart, for the front page."""
    if parts is None or when is None or pd.Timestamp(when) not in parts.index:
        return ""
    now = parts.loc[pd.Timestamp(when)]
    volatile, energy = float(now[VOLATILE].sum()), float(now["cpi_energy_volatile_index"])
    return f.t(f" De los {f.num(now['headline'], 1)} puntos porcentuales de inflación, los precios volátiles aportaron "
               f"{f.num(volatile, 1)} (la energía, {f.num(energy, 1)}).",
               f" Of the {f.num(now['headline'], 1)} percentage points of inflation, volatile prices contributed "
               f"{f.num(volatile, 1)} (energy, {f.num(energy, 1)}).")


SHORT = {  # the names of the house measures (measures/cpi_components)
    "cpi_services_sv_index": "services_sv",
    "cpi_goods_sv_index": "goods_sv",
    "cpi_food_volatile_index": "food_volatile",
    "cpi_energy_volatile_index": "energy_volatile",
    "cpi_rest_volatile_index": "rest_volatile",
}


def fit_gap_at(d: Data, when: pd.Timestamp) -> float:
    """The largest fit gap (% of the headline) of the baskets behind the 12-month change at ``when``."""
    frame = inputs(d)
    k = basket_of(when)
    if frame is None or k is None:
        return float("nan")
    weights = basket_weights(frame)
    used = [k] if when - pd.DateOffset(months=12) >= LINKS[k] else [k - 1, k]
    if any(j not in weights for j in used):
        return float("nan")
    return max(weights[j][1] for j in used)
