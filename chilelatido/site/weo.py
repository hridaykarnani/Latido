"""Internacional, Comparar países: the IMF's World Economic Outlook for up to four economies the reader picks.

One chart per indicator (growth, inflation, unemployment, fiscal balance, public debt, current account, GDP per
capita), shown one at a time with buttons, as a levels/changes switch is. Each chart's spec carries every economy's
series in "pool"; the picker's checkboxes choose which of them the charts draw (site/static/charts.js), up to the four
series colors, and each chosen economy keeps its color while it stays chosen. The server draws the default choice
(chilelatido.imf.DEFAULT), so the page reads without scripts. Years from the WEO's first projection year on are
drawn dashed ("dashFrom").
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pandas as pd

from chilelatido.imf import COUNTRIES, DEFAULT, INDICATORS, PICKER_GROUPS, SHORT, edition_name
from chilelatido.site.charts import Switch, chart, encode
from chilelatido.site.data import Data
from chilelatido.site.fmt import F, _ok
from chilelatido.site.home import Panel
from chilelatido.site.sections import Section

KEY = "weo"  # the picker's key: both language versions share it
MAX_PICKS = 4  # the palette's four series colors
SINCE = "2000-01-01"  # the opening view; the data reach back to 1980


@dataclass
class CountryPicker:
    """The economies a group of charts draws: the chosen ones as chips that can be removed, and a list to add another
    (rendered by the macro "picker", driven by site/static/charts.js)."""

    key: str
    legend: str
    hint: str
    add: str  # the list's first line, "Agregar una economía"
    full: str  # the same line when four are chosen
    remove: str  # the start of each chip's remove button label, "Quitar" + the economy's name
    groups: list[tuple[str, list[tuple[str, str]]]]  # (group name, [(code, name)])
    chosen: list[tuple[str, str, int]]  # (code, name, color slot) drawn by default
    target: str  # the data-key of the charts' switch
    max: int = MAX_PICKS
    is_picker = True
    is_switch = False
    id: str = ""
    title: str = ""
    labels: list = field(default_factory=list)

    @property
    def default(self) -> str:
        return ",".join(code for code, _, _ in self.chosen)

    @property
    def chosen_codes(self) -> set[str]:
        return {code for code, _, _ in self.chosen}


def weo_frames(d: Data) -> dict[str, pd.DataFrame]:
    """data/imf/<INDICATOR>.csv as frames of years (as dates) by economy."""
    out = {}
    folder = d.root.parent / "imf"
    for indicator, *_ in INDICATORS:
        path = folder / f"{indicator}.csv"
        if path.exists():
            frame = pd.read_csv(path).set_index("year").sort_index()
            frame.index = pd.to_datetime(frame.index.astype(str) + "-01-01")
            out[indicator] = frame
    return out


def weo_source(d: Data) -> dict:
    path = d.root.parent / "imf" / "source.json"
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return {}


def names(f: F) -> dict[str, str]:
    return {code: f.t(es, en) for code, _, es, en, _ in COUNTRIES}


def value(frame: pd.DataFrame, code: str, year: int) -> float:
    try:
        return float(frame.loc[pd.Timestamp(f"{year}-01-01"), code])
    except (KeyError, ValueError):
        return float("nan")


def mark_projected(label: str, first: int, mark: str) -> str:
    """ "2027" -> "2027 (proy.)" for years from the WEO's first projection year on."""
    try:
        return f"{label} ({mark})" if int(label) >= first else label
    except ValueError:
        return label


def compare_section(d: Data, f: F) -> Section | None:
    t = f.t
    frames, source = weo_frames(d), weo_source(d)
    if "NGDP_RPCH" not in frames:
        return None
    named = names(f)
    first = source.get("first_projection")
    views, labels = [], []
    for indicator, es, en, _low, _high, decimals in INDICATORS:
        frame = frames.get(indicator)
        if frame is None:
            continue
        pool = {}
        for code in named:
            if code in frame:
                s = frame[code].dropna()
                if len(s) and s.index[-1].year >= 2020:  # no economy whose series stopped long ago
                    pool[code] = s
        lines = [(named[code], pool[code], slot) for slot, code in enumerate(DEFAULT, 1) if code in pool]
        unit = "" if indicator == "PPPPC" else "%"
        c = chart(f, f"chart-weo-{indicator.lower()}", t(es, en), lines, since=SINCE, start="1980-01-01", xfmt="year",
                  frequency="ANNUAL", unit=unit, decimals=decimals, rows=14,
                  refs=[{"name": "", "value": 0}] if indicator in ("NGDP_RPCH", "GGXCNL_NGDP", "BCA_NGDPD") else None)
        c.spec["pool"] = [{"code": code, "name": named[code], **encode(s)} for code, s in pool.items()]
        c.spec["picker"] = KEY
        if first:
            c.spec["dashFrom"] = f"{first}-01-01"
            c.spec["projected"] = t("proy.", "proj.")
            c.table_rows = [[mark_projected(row[0], first, c.spec["projected"]), *row[1:]] for row in c.table_rows]
        views.append(c)
        labels.append(t(*SHORT[indicator]))
    if not views:
        return None
    switch = Switch(views, labels, 0)
    groups = []
    for group, g_es, g_en in PICKER_GROUPS:
        options = [(code, named[code]) for code, _, _, _, g in COUNTRIES if g == group]
        groups.append((t(g_es, g_en), options))
    picker = CountryPicker(KEY, t("Economías", "Economies"), t("Hasta cuatro a la vez", "Up to four at a time"),
                           t("Agregar una economía", "Add an economy"),
                           t("Quite una para agregar otra", "Remove one to add another"), t("Quitar", "Remove"),
                           groups, [(code, named[code], slot) for slot, code in enumerate(DEFAULT, 1)], switch.key)
    growth = frames["NGDP_RPCH"]
    edition = source.get("edition", "")
    reading = ""
    if first:
        nxt = first + 1
        chl_now, chl, lac, wld = (value(growth, c, y) for c, y in (("CHL", first), ("CHL", nxt), ("LAC", nxt), ("WLD", nxt)))
        if all(_ok(v) for v in (chl_now, chl, lac, wld)):
            reading = t(f"En el informe Perspectivas de la economía mundial de {edition_name(True, edition)}, el FMI "
                        f"proyecta que el PIB de Chile crecerá {f.pct(chl_now, 1)} en {first} y {f.pct(chl, 1)} en {nxt}. "
                        f"Para {nxt} proyecta {f.pct(lac, 1)} en América Latina y el Caribe y {f.pct(wld, 1)} en el mundo.",
                        f"In the {edition} World Economic Outlook, the IMF projects Chile's GDP to grow {f.pct(chl_now, 1)} "
                        f"in {first} and {f.pct(chl, 1)} in {nxt}. For {nxt} it projects {f.pct(lac, 1)} for Latin "
                        f"America and the Caribbean and {f.pct(wld, 1)} for the world.")
    dashed = t(f" Desde {first}, estimaciones y proyecciones del FMI (línea punteada).",
               f" From {first}, IMF estimates and projections (dashed line).") if first else ""
    footnote = t("Fuente: Fondo Monetario Internacional, Perspectivas de la economía mundial (World Economic Outlook)"
                 + (f", edición de {edition_name(True, edition)}" if edition else "") + ", www.imf.org/external/datamapper. "
                 "Datos anuales. Los grupos de países son los del FMI. Algunas economías no tienen todas las series."
                 + dashed,
                 "Source: International Monetary Fund, World Economic Outlook" + (f", {edition} edition" if edition else "")
                 + ", www.imf.org/external/datamapper. Annual data. Country groups are the IMF's. Some economies lack "
                 "some series." + dashed)
    return Section("comparar", t("Comparar países", "Compare countries"), t(
        "Chile frente a las economías que elija, con los datos anuales y las proyecciones del FMI.",
        "Chile against the economies you choose, with the IMF's annual data and projections."), [Panel(
            t("Datos y proyecciones del FMI", "IMF data and projections"), reading, [picker, switch], footnote)])
