"""The IMF's World Economic Outlook (WEO) through its DataMapper API, for Internacional, Comparar países.

Annual data from 1980 with the IMF's projections five years ahead, for a curated list of economies and five country
groups (COUNTRIES). Endpoints (https://www.imf.org/external/datamapper/api/):

- /v1/<INDICATOR>: {"values": {"<INDICATOR>": {"<code>": {"<year>": value, ...}, ...}}}, every country and group;
- /v1/groups and /v1/regions: {"groups": {"<code>": {"label": ...}}}, to find the groups' codes by their label;
- /v1/indicators: each indicator's label, unit and source, which names the WEO edition ("World Economic Outlook
  (October 2026)"); /v2/indicators adds "projection-year", the first year that is a projection.

IMF data may be reused with the source cited. They are committed under data/imf/ (one CSV per indicator: year, then a
column per economy) with data/imf/source.json naming the edition.
"""

from __future__ import annotations

import json
import re

import pandas as pd

API = "https://www.imf.org/external/datamapper/api/v1"
API_V2 = "https://www.imf.org/external/datamapper/api/v2"
FIRST_YEAR = 1980

# code, Spanish, English, minimum plausible value, maximum, decimals shown
INDICATORS = [
    ("NGDP_RPCH", "Crecimiento del PIB real, %", "Real GDP growth, %", -60, 100, 1),
    ("PCPIPCH", "Inflación, promedio del año, %", "Inflation, annual average, %", -30, 100_000, 1),
    ("LUR", "Tasa de desempleo, %", "Unemployment rate, %", 0, 60, 1),
    ("GGXCNL_NGDP", "Balance del gobierno general, % del PIB", "General government balance, % of GDP", -100, 100, 1),
    ("GGXWDG_NGDP", "Deuda bruta del gobierno general, % del PIB", "General government gross debt, % of GDP", 0, 600, 1),
    ("BCA_NGDPD", "Cuenta corriente, % del PIB", "Current account, % of GDP", -100, 100, 1),
    ("PPPPC", "PIB per cápita, dólares internacionales (PPA)", "GDP per capita, international dollars (PPP)", 100,
     500_000, 0),
]
SHORT = {  # the views' buttons: Spanish, English
    "NGDP_RPCH": ("Crecimiento", "Growth"),
    "PCPIPCH": ("Inflación", "Inflation"),
    "LUR": ("Desempleo", "Unemployment"),
    "GGXCNL_NGDP": ("Balance fiscal", "Fiscal balance"),
    "GGXWDG_NGDP": ("Deuda pública", "Public debt"),
    "BCA_NGDPD": ("Cuenta corriente", "Current account"),
    "PPPPC": ("PIB per cápita", "GDP per capita"),
}

# The site's code, the IMF's code (None for groups: found by label), Spanish, English, picker group
COUNTRIES = [
    ("CHL", "CHL", "Chile", "Chile", "america"),
    ("ARG", "ARG", "Argentina", "Argentina", "america"),
    ("BOL", "BOL", "Bolivia", "Bolivia", "america"),
    ("BRA", "BRA", "Brasil", "Brazil", "america"),
    ("COL", "COL", "Colombia", "Colombia", "america"),
    ("CRI", "CRI", "Costa Rica", "Costa Rica", "america"),
    ("DOM", "DOM", "República Dominicana", "Dominican Republic", "america"),
    ("ECU", "ECU", "Ecuador", "Ecuador", "america"),
    ("SLV", "SLV", "El Salvador", "El Salvador", "america"),
    ("GTM", "GTM", "Guatemala", "Guatemala", "america"),
    ("HND", "HND", "Honduras", "Honduras", "america"),
    ("MEX", "MEX", "México", "Mexico", "america"),
    ("NIC", "NIC", "Nicaragua", "Nicaragua", "america"),
    ("PAN", "PAN", "Panamá", "Panama", "america"),
    ("PRY", "PRY", "Paraguay", "Paraguay", "america"),
    ("PER", "PER", "Perú", "Peru", "america"),
    ("URY", "URY", "Uruguay", "Uruguay", "america"),
    ("USA", "USA", "Estados Unidos", "United States", "america"),
    ("CAN", "CAN", "Canadá", "Canada", "america"),
    ("DEU", "DEU", "Alemania", "Germany", "europa"),
    ("ESP", "ESP", "España", "Spain", "europa"),
    ("FRA", "FRA", "Francia", "France", "europa"),
    ("ITA", "ITA", "Italia", "Italy", "europa"),
    ("GBR", "GBR", "Reino Unido", "United Kingdom", "europa"),
    ("PRT", "PRT", "Portugal", "Portugal", "europa"),
    ("POL", "POL", "Polonia", "Poland", "europa"),
    ("NOR", "NOR", "Noruega", "Norway", "europa"),
    ("CHN", "CHN", "China", "China", "asia"),
    ("IND", "IND", "India", "India", "asia"),
    ("JPN", "JPN", "Japón", "Japan", "asia"),
    ("KOR", "KOR", "Corea del Sur", "South Korea", "asia"),
    ("IDN", "IDN", "Indonesia", "Indonesia", "asia"),
    ("VNM", "VNM", "Vietnam", "Vietnam", "asia"),
    ("AUS", "AUS", "Australia", "Australia", "asia"),
    ("NZL", "NZL", "Nueva Zelanda", "New Zealand", "asia"),
    ("ZAF", "ZAF", "Sudáfrica", "South Africa", "otros"),
    ("TUR", "TUR", "Turquía", "Türkiye", "otros"),
    ("SAU", "SAU", "Arabia Saudita", "Saudi Arabia", "otros"),
    ("WLD", None, "Mundo", "World", "grupos"),
    ("AE", None, "Economías avanzadas", "Advanced economies", "grupos"),
    ("EMDE", None, "Economías emergentes y en desarrollo", "Emerging and developing economies", "grupos"),
    ("LAC", None, "América Latina y el Caribe", "Latin America and the Caribbean", "grupos"),
    ("EA", None, "Zona euro", "Euro area", "grupos"),
]
GROUP_LABELS = {  # the site's code: the IMF's label, and the code it has used, as a fallback
    "WLD": ("World", "WEOWORLD"),
    "AE": ("Advanced economies", "ADVEC"),
    "EMDE": ("Emerging market and developing economies", "OEMDC"),
    "LAC": ("Latin America and the Caribbean", "LAC"),
    "EA": ("Euro area", "EURO"),
}
PICKER_GROUPS = [("america", "América", "Americas"), ("europa", "Europa", "Europe"),
                 ("asia", "Asia y el Pacífico", "Asia and the Pacific"), ("otros", "Otros", "Others"),
                 ("grupos", "Grupos de países", "Country groups")]
DEFAULT = ["CHL", "LAC", "USA", "CHN"]  # Chile against its region and the two largest economies


def _norm(label: str) -> str:
    return re.sub(r"[^a-z]", "", label.lower())


def group_codes(listings: list[dict]) -> dict[str, str]:
    """The IMF's codes for the site's groups, matched by label in the /groups and /regions listings; the known code
    when no label matches."""
    by_label = {}
    for listing in listings:
        for code, item in listing.items():
            label = item.get("label") if isinstance(item, dict) else None
            if label:
                by_label.setdefault(_norm(label), code)
    return {site: by_label.get(_norm(label), fallback) for site, (label, fallback) in GROUP_LABELS.items()}


def listing(payload: bytes | str, key: str) -> dict:
    data = json.loads(payload)
    out = data.get(key)
    if not isinstance(out, dict):
        raise ValueError(f"no {key!r} in the answer")
    return out


def parse_values(payload: bytes | str, indicator: str, codes: dict[str, str], low: float, high: float) -> pd.DataFrame:
    """Years by the site's codes (columns) from a /v1/<INDICATOR> answer; refuses values outside [low, high]."""
    data = json.loads(payload)
    values = (data.get("values") or {}).get(indicator)
    if not isinstance(values, dict) or not values:
        raise ValueError(f"{indicator}: no values in the answer")
    columns = {}
    for site, imf in codes.items():
        years = values.get(imf) or {}
        series = pd.Series({int(y): float(v) for y, v in years.items() if v is not None and str(y).isdigit()},
                           dtype=float)
        if not series.empty:
            columns[site] = series
    frame = pd.DataFrame(columns).sort_index()
    frame = frame[frame.index >= FIRST_YEAR]
    frame.index.name = "year"
    outside = (frame < low) | (frame > high)
    if outside.to_numpy().any():
        code = outside.any()[outside.any()].index[0]
        year = outside.index[outside[code]][0]
        raise ValueError(f"{indicator}: {int(outside.to_numpy().sum())} values outside {low} to {high}, e.g. {code} "
                         f"{year}: {frame.loc[year, code]}")
    if "CHL" not in frame or frame["CHL"].dropna().empty:
        raise ValueError(f"{indicator}: no values for Chile")
    return frame


def edition(payload: bytes | str) -> tuple[str, int | None]:
    """The WEO edition ("October 2026") and the first projection year from an /indicators answer, read on the growth
    indicator; the projection year falls back to the edition's year."""
    item = listing(payload, "indicators").get("NGDP_RPCH", {})
    source = item.get("source") or ""
    match = re.search(r"\(([A-Za-z]+ \d{4})\)", source)
    name = match.group(1) if match else source.strip()
    year = item.get("projection-year")
    if not isinstance(year, int):
        found = re.search(r"(\d{4})", name)
        year = int(found.group(1)) if found else None
    return name, year


MONTHS_ES = {"January": "enero", "April": "abril", "July": "julio", "October": "octubre"}


def edition_name(f_es: bool, name: str) -> str:
    """ "October 2026" -> "octubre de 2026" in Spanish."""
    if not f_es:
        return name
    parts = name.split()
    if len(parts) == 2 and parts[0] in MONTHS_ES:
        return f"{MONTHS_ES[parts[0]]} de {parts[1]}"
    return name


# ---------------------------------------------------------------- the IMF's financial conditions index for Chile

# The data of Figure 3.2 of the April 2017 Global Financial Stability Report ("Selected Advanced and Emerging Market
# Economies: Financial Conditions Indices", standard deviations, higher is tighter): one block per economy, a row with
# its name ("3. Chile"), a row of months ("Jan-99" ...) and a row "FCI" with the values. Chile runs from January 1999
# to June 2016. The index is the chapter's: a factor model with time-varying parameters (Koop and Korobilis 2014) on
# financial indicators, purged of industrial production growth and inflation (GFSR April 2017, Annex 3.1).
GFSR_FCI_URL = "https://www.imf.org/-/media/files/publications/gfsr/2017/april/figure3-2d.csv"
GFSR_FCI_NAME = "Global Financial Stability Report, April 2017, Figure 3.2"
FCI_RANGE = (-6.0, 10.0)  # plausible standard deviations
FCI_MIN_MONTHS = 120


def parse_gfsr_fci(payload: bytes | str, country: str = "Chile") -> pd.Series:
    """The country's FCI from the figure's CSV, monthly (month-start dates). Refuses a layout it does not recognize:
    no block for the country, months and values of different lengths, months that are not consecutive, values out of
    FCI_RANGE or fewer than FCI_MIN_MONTHS."""
    import csv
    import io

    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
    name = re.compile(rf"^\d+\.\s*{re.escape(country)}$", re.I)
    start = next((k for k, r in enumerate(rows) if r and name.match(r[0])), None)
    if start is None:
        raise ValueError(f"no block for {country}")
    months = values = None
    for r in rows[start + 1:]:
        if r and name.match(r[0]) is None and re.match(r"^\d+\.\s*\S", r[0] or ""):
            break  # the next economy's block
        cells = [c for c in r[1:] if c]
        if not r or not cells:
            continue
        if not r[0] and months is None:
            months = pd.to_datetime(cells, format="%b-%y")
        elif r[0].upper() == "FCI" and values is None:
            values = [float(c) for c in cells]
    if months is None or values is None:
        raise ValueError(f"{country}: no months or no FCI row")
    if len(months) != len(values):
        raise ValueError(f"{country}: {len(months)} months but {len(values)} values")
    series = pd.Series(values, index=pd.DatetimeIndex(months, name="date"), name="fci")
    expected = pd.date_range(series.index[0], periods=len(series), freq="MS")
    if not series.index.equals(expected):
        raise ValueError(f"{country}: the months are not consecutive")
    low, high = FCI_RANGE
    if ((series < low) | (series > high)).any() or len(series) < FCI_MIN_MONTHS:
        raise ValueError(f"{country}: values out of range or too few months ({len(series)})")
    return series
