"""INE's monthly production and commerce indices on Actividad, Sectores: the Índice de Producción Industrial (mining,
manufacturing, and electricity, gas and water) and the Índice de Actividad del Comercio, base 2018 = 100, as the
Banco Central's database carries them. INE publishes them at the end of the following month, a few days before the
IMACEC of the same month."""

from __future__ import annotations

from chilelatido.site.charts import chart, year_change
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, last
from chilelatido.site.home import Panel, Row, _row_growth

PARTS = [  # key, Spanish, English, chart slot (None: in the reading only)
    ("ine_mining_production", "Minería", "Mining", 1),
    ("ine_manufacturing_production", "Manufactura", "Manufacturing", 2),
    ("ine_commerce_activity", "Comercio (IAC)", "Commerce (IAC)", 3),
]


def _change(d: Data, key: str):
    s = d(key)
    return year_change(s, "MONTHLY") if s is not None and len(s) > 12 else None


def ine_production_panel(d: Data, f: F) -> Panel | None:
    from chilelatido.site.sections import moved

    t = f.t
    total = _change(d, "ine_industrial_production")
    parts = {key: _change(d, key) for key, *_ in PARTS}
    utilities = _change(d, "ine_utilities_production")
    if total is None or any(v is None for v in parts.values()):
        return None
    when, value = last(total)

    def at(series):
        return float(series[when]) if series is not None and when in series.index else float("nan")

    mining, manufacturing, commerce = (at(parts[key]) for key, *_ in PARTS)
    reading = t(
        f"En {f.period(when, 'MONTHLY')}, la producción industrial del INE {moved(f, value)} en 12 meses: la minera "
        f"{moved(f, mining)}, la manufacturera {moved(f, manufacturing)} y la de electricidad, gas y agua "
        f"{moved(f, at(utilities))}. La actividad del comercio {moved(f, commerce)}.",
        f"In {f.period(when, 'MONTHLY')}, INE's industrial production {moved(f, value)} over 12 months: mining "
        f"{moved(f, mining)}, manufacturing {moved(f, manufacturing)} and electricity, gas and water "
        f"{moved(f, at(utilities))}. Commercial activity {moved(f, commerce)}.")
    lines = [(t(es, en), parts[key], slot) for key, es, en, slot in PARTS]
    return Panel(
        t("Producción y comercio del INE", "INE's production and commerce"), reading,
        [chart(f, "chart-ine-production", t("Variación en 12 meses, %", "12-month change, %"), lines, since="2019-01-01",
               signed=True, refs=[{"name": "", "value": 0}])],
        t("Índices del INE, base 2018 = 100, series originales: producción minera y manufacturera, que con la de "
          "electricidad, gas y agua forman el Índice de Producción Industrial (IPI), y actividad del comercio a precios "
          "constantes (IAC). Se publican a fines del mes siguiente, unos días antes del Imacec del mismo mes.",
          "INE's indices, base 2018 = 100, original series: mining and manufacturing production, which with electricity, "
          "gas and water make up the industrial production index (IPI), and commercial activity at constant prices (IAC). "
          "Published at the end of the following month, a few days before the IMACEC for the same month."),
    )


def production_rows(d: Data, f: F) -> list[Row]:
    """Rows for the Actividad page's latest-readings table: INE's industrial production and commerce indices."""
    t = f.t
    rows = []
    if d("ine_industrial_production") is not None:
        rows.append(_row_growth(d, f, "ine_industrial_production", t("Producción industrial (INE), variación en 12 meses",
                                                                      "Industrial production (INE), 12-month change"),
                                note=t("minería, manufactura y electricidad, gas y agua",
                                       "mining, manufacturing and electricity, gas and water")))
    if d("ine_commerce_activity") is not None:
        rows.append(_row_growth(d, f, "ine_commerce_activity", t("Actividad del comercio (IAC), variación en 12 meses",
                                                                  "Commercial activity (IAC), 12-month change"),
                                note=t("a precios constantes", "at constant prices")))
    return rows
