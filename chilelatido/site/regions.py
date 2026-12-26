"""The region picker: on Empleo and Actividad, the regional charts draw up to four regions the reader picks against the
national figure in gray (the sum of the regions for the regional accounts).

One picker per page, above a switch of views (unemployment, employment and informality on Empleo; GDP, household
consumption and goods exports on Actividad). Both pickers share the key "regiones", so the regions a reader picks
on one page are the ones the other opens with, in this browser (site/static/charts.js keeps the choice). The build
draws the default choice, the four regions with the largest GDP at current prices in the latest year of the regional
accounts, so the page reads without scripts.
"""

from __future__ import annotations

import pandas as pd

from chilelatido.site.charts import Chart, Picker, chart, pick
from chilelatido.site.data import Data
from chilelatido.site.fmt import F

KEY = "regiones"  # shared by Actividad and Empleo and by both languages
REGIONS = [  # Banco Central region code, name, north to south (INE and the Banco Central list them this way)
    ("15", "Arica y Parinacota"), ("01", "Tarapacá"), ("02", "Antofagasta"), ("03", "Atacama"), ("04", "Coquimbo"),
    ("05", "Valparaíso"), ("13", "Metropolitana"), ("06", "O'Higgins"), ("07", "Maule"), ("16", "Ñuble"),
    ("08", "Biobío"), ("09", "La Araucanía"), ("14", "Los Ríos"), ("10", "Los Lagos"), ("11", "Aysén"), ("12", "Magallanes"),
]
NAMES = dict(REGIONS)
FALLBACK = ("13", "02", "05", "08")  # the four largest regional economies in every year since 2013
PICKS = 4


def default_regions(d: Data) -> list[str]:
    """The four regions with the largest GDP at current prices in the latest year all regions have, largest first."""
    from chilelatido.site.tracker_panels import regional_shares

    _, shares = regional_shares(d)
    if len(shares) < PICKS:
        return list(FALLBACK)
    return [code for code, _ in sorted(shares.items(), key=lambda item: (-item[1], item[0]))[:PICKS]]


def region_picker(f: F, d: Data, target: str) -> Picker:
    """The chips and the list of the sixteen regions, for the switch whose key is ``target``."""
    t = f.t
    chosen = default_regions(d)
    return Picker(KEY, t("Regiones", "Regions"), t("Hasta cuatro a la vez", "Up to four at a time"),
                  t("Agregar una región", "Add a region"), t("Quite una para agregar otra", "Remove one to add another"),
                  t("Quitar", "Remove"), [(t("De norte a sur", "North to south"), list(REGIONS))],
                  [(code, NAMES[code], slot) for slot, code in enumerate(chosen, 1)], target, max=PICKS)


def region_chart(f: F, d: Data, cid: str, title: str, reference: tuple[str, pd.Series | None],
                 pool: dict[str, pd.Series | None], **options) -> Chart:
    """A chart of the default regions against ``reference`` (name, series), drawn in gray, carrying every region's
    series so the picker can swap them. ``options`` go to ``chart``."""
    def present(s: pd.Series | None) -> pd.Series | None:
        return s if s is not None and not s.dropna().empty else None

    lines = [(reference[0], present(reference[1]), 0, "reference")]
    lines += [(NAMES[code], present(pool.get(code)), slot) for slot, code in enumerate(default_regions(d), 1)]
    c = chart(f, cid, title, lines, **options)
    return pick(c, KEY, {code: (NAMES[code], pool.get(code)) for code, _ in REGIONS})
