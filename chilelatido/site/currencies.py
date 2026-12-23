"""Internacional, Monedas: the Chilean peso against its neighbors' currencies and the large economies', all measured by
their value in US dollars. The Banco Central's database quotes each currency per dollar (an increase is a weaker
currency); the site turns that into dollars per unit, so a rise means the currency gained."""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import chart
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section, bar_table

CURRENCIES = [  # key (units per US dollar), Spanish, English
    ("usd_observed", "peso chileno", "Chilean peso"),
    ("fx_pen", "sol peruano", "Peruvian sol"),
    ("fx_cop", "peso colombiano", "Colombian peso"),
    ("fx_mxn", "peso mexicano", "Mexican peso"),
    ("fx_brl", "real brasileño", "Brazilian real"),
    ("fx_eur", "euro", "euro"),
    ("fx_cny", "yuan", "yuan"),
]
REGION = ["usd_observed", "fx_pen", "fx_cop", "fx_mxn", "fx_brl"]  # ranked in the reading
CHARTED = ["usd_observed", "fx_pen", "fx_cop", "fx_mxn"]  # the Pacific Alliance, as on the page's other charts


def change_12m(per_dollar: pd.Series, when: pd.Timestamp) -> float:
    """Change in a currency's value in dollars over the 12 months to ``when``, %, from its quote per dollar: the last
    quote on or before ``when`` against the last one on or before the same day a year earlier. Positive: it gained."""
    s = per_dollar.dropna()
    now, then = s.loc[:when], s.loc[: when - pd.DateOffset(years=1)]
    if now.empty or then.empty:
        return float("nan")
    return (float(then.iloc[-1]) / float(now.iloc[-1]) - 1) * 100


def currencies_section(d: Data, f: F) -> Section | None:
    t = f.t
    quotes = {key: d(key) for key, *_ in CURRENCIES}
    quotes = {k: s.dropna() for k, s in quotes.items() if s is not None and len(s.dropna()) > 300}
    if not all(k in quotes for k in REGION):
        return None
    when = min(s.index[-1] for s in quotes.values())
    names = {key: (es, en) for key, es, en in CURRENCIES}
    changes = {k: change_12m(s, when) for k, s in quotes.items()}
    day = f.day(when)

    def moved_es(value):
        return f"se apreció {f.pct(value, 1)}" if value >= 0 else f"se depreció {f.pct(-value, 1)}"

    def moved_en(value):
        return f"gained {f.pct(value, 1)}" if value >= 0 else f"lost {f.pct(-value, 1)}"

    clp = changes["usd_observed"]
    region = sorted(((changes[k], k) for k in REGION if _ok(changes[k])), reverse=True)
    (best_v, best), (worst_v, worst) = region[0], region[-1]
    reading_es = (f"En los 12 meses al {day}, el peso chileno {moved_es(clp)} frente al dólar. Entre las monedas de la región, "
                  f"la de mejor desempeño fue el {names[best][0]} ({f.pct(best_v, 1, signed=True)}) y la de peor, el "
                  f"{names[worst][0]} ({f.pct(worst_v, 1, signed=True)}).")
    reading_en = (f"In the 12 months to {day}, the Chilean peso {moved_en(clp)} against the dollar. Among the region's "
                  f"currencies, the {names[best][1]} did best ({f.pct(best_v, 1, signed=True)}) and the {names[worst][1]} "
                  f"worst ({f.pct(worst_v, 1, signed=True)}).")
    if _ok(changes.get("fx_eur", float("nan"))):
        reading_es += f" El euro {moved_es(changes['fx_eur'])}."
        reading_en += f" The euro {moved_en(changes['fx_eur'])}."

    # Value in dollars, indexed to 100 on the first day all the region's currencies share in the last two years.
    start = when - pd.DateOffset(years=2)
    values = pd.concat({k: 1 / quotes[k].loc[start:when] for k in CHARTED}, axis=1).dropna()
    if values.empty:
        return None
    base = values.index[0]
    index = values / values.iloc[0] * 100
    lines = [(t(names[k][0][0].upper() + names[k][0][1:], names[k][1][0].upper() + names[k][1][1:]), index[k], i + 1)
             for i, k in enumerate(CHARTED)]
    items = [(t(names[k][0][0].upper() + names[k][0][1:], names[k][1][0].upper() + names[k][1][1:]), changes[k], day,
              k == "usd_observed") for k, *_ in CURRENCIES if k in quotes]
    panel = Panel(
        t("El peso y las monedas de la Alianza del Pacífico", "The peso and the Pacific Alliance's currencies"),
        t(reading_es, reading_en),
        [chart(f, "chart-currencies", t(f"Valor en dólares, índice ({f.day(base)} = 100)",
                                        f"Value in dollars, index ({f.day(base)} = 100)"),
               lines, since=f"{base:%Y-%m-%d}", xfmt="day", frequency="DAILY", refs=[{"name": "", "value": 100}],
               decimals=1, unit="", rows=12)],
        t("Banco Central de Chile: tipo de cambio de cada moneda por dólar. El peso chileno es el dólar observado. El valor "
          "en dólares es el inverso de esa cotización, así que un alza es una moneda más fuerte. Las cotizaciones de cada "
          "moneda pueden corresponder a horas distintas del día.",
          "Banco Central de Chile: each currency's rate per dollar. The Chilean peso is the observed dollar. The value in "
          "dollars is the inverse of that quote, so a rise is a stronger currency. Each currency's quote may be taken at a "
          "different time of day."),
    )
    from chilelatido.site.peso_drivers import peso_panel  # imports the home page's Panel too

    drivers = peso_panel(d, f)
    return Section("monedas", t("Monedas", "Currencies"), t(
        "Cuánto valen en dólares el peso chileno y las monedas de sus vecinos y de las grandes economías, y qué movió "
        "al peso.",
        "What the Chilean peso and the currencies of its neighbors and the large economies are worth in dollars, and "
        "what moved the peso."),
        [panel] + ([drivers] if drivers is not None else []), bars=[bar_table(f, t("Cambio en 12 meses frente al dólar", "12-month change against the dollar"), items,
                                 head=[t("Moneda", "Currency"), t("Cambio", "Change"), t("Hasta", "To")])],
        side=True)  # the chart on one half, the table on the other
