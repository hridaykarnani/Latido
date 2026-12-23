"""INE readers: file listings and the anonymized CPI price microdata.

INE's statistics pages list their downloads through two POST endpoints on each page,
<page>/hijosCarpeta/ (subfolders) and <page>/getArchivos/ (files), keyed by folder id;
both answer JSON (folder[] with Titulo and Id; documento[] with Titulo, Url, Tipo, Peso).

The CPI microdata zip holds "Base anonimizada IPC 2023.csv": one row per outlet (FUENTE)
and variety (DIVISION..VARIEDAD), separated by backslashes, with six blocks of monthly
columns from January 2024: pm_ (average price), pm_16_ (a non-comparable replacement price
kept to compare with the next month), Reemplaza_ (replacement accepted, SI/NO),
Estado_lev_ (collected that month, 1/0), Cantidad_ (quantity) and Unidad_ (unit).
Rent, utilities, education, telecom, insurance and a few other products are withheld for
statistical secrecy (see "Productos excluidos" in the zip).
"""

from __future__ import annotations

import io
import re
import zipfile

import numpy as np
import pandas as pd
import requests

from chilelatido.vintage import VintageStore
from chilelatido.web import USER_AGENT

CPI_PAGE = "https://www.ine.gob.cl/estadisticas-por-tema/precios-e-inflacion/indice-de-precios-al-consumidor"
CPI_DATABASES_FOLDER = "c1c8462e-4186-4568-ac27-ab8ebe322058"
CPI_MICRODATA_TITLE = "IPC Base anual 2023=100"
CPI_MICRODATA_URL = ("https://www.ine.gob.cl/docs/default-source/índice-de-precios-al-consumidor/bbdd/documentos/"
                     "ipc-base-anual-2023-100.zip")
IDS = ["FUENTE", "DIVISION", "GRUPO", "CLASE", "SUBCLASE", "PRODUCTO", "VARIEDAD", "Glosa_Producto"]
QUOTE = IDS[:7]  # one outlet and variety
FIELDS = {"pm_16": "replacement_price", "pm": "price", "reemplaza": "replacement_accepted",
          "estado_lev": "collected", "cantidad": "quantity", "unidad": "unit"}
MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
          "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "sept": 9,
          "set": 9, "oct": 10, "nov": 11, "dic": 12}
_COLUMN = re.compile(r"^(pm_16|pm|reemplaza|estado_lev|cantidad|unidad)_([a-z]+)(\d{4})$", re.I)


# ---------------------------------------------------------------- listings


def list_folder(page: str, folder: str, session: requests.Session, store: VintageStore | None = None) -> dict:
    """Subfolders and files of one download folder on an INE statistics page."""
    out = {}
    for endpoint, field in (("hijosCarpeta", "folder"), ("getArchivos", "documento")):
        response = session.post(f"{page}/{endpoint}/", data={"idFolder": folder}, timeout=60,
                                headers={"User-Agent": USER_AGENT})
        if store is not None:
            store.save_bytes("web", f"ine_{endpoint}_{folder}", response.content,
                             meta={"url": f"{page}/{endpoint}/", "form": {"idFolder": folder}, "status": response.status_code})
        out[field] = response.json().get(field) or []
    return out


def https(url: str) -> str:
    return "https://" + url.split("://", 1)[1] if url.startswith("http://") else url


def microdata_url(session: requests.Session, store: VintageStore | None = None) -> str:
    """The current CPI microdata zip, as INE lists it; the known address if the listing fails."""
    try:
        files = list_folder(CPI_PAGE, CPI_DATABASES_FOLDER, session, store)["documento"]
    except (requests.RequestException, ValueError):
        return CPI_MICRODATA_URL
    for item in files:
        if item.get("Titulo", "").strip().lower() == CPI_MICRODATA_TITLE.lower() and item.get("Url"):
            return https(item["Url"])
    return CPI_MICRODATA_URL


# ---------------------------------------------------------------- microdata


def parse_column(name: str) -> tuple[str, pd.Timestamp] | None:
    """'Pm_16_Julio2024' -> ('replacement_price', 2024-07-01); None for id columns."""
    match = _COLUMN.match(name.strip())
    if not match:
        return None
    prefix, month, year = match.group(1).lower(), match.group(2).lower(), int(match.group(3))
    if month not in MONTHS:
        return None
    return FIELDS[prefix], pd.Timestamp(year=year, month=MONTHS[month], day=1)


def _read_member(archive: zipfile.ZipFile, pattern: str) -> pd.DataFrame:
    name = next(n for n in archive.namelist() if re.search(pattern, n, re.I) and n.lower().endswith(".csv"))
    raw = archive.read(name)
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    return pd.read_csv(io.StringIO(text), sep="\\", dtype=str, keep_default_na=False, engine="c")


def read_cpi_microdata(zipped: bytes) -> pd.DataFrame:
    """Long format: one row per outlet, variety and month."""
    with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
        wide = _read_member(archive, r"base anonimizada")
    wide.columns = [c.strip() for c in wide.columns]
    blocks: dict[pd.Timestamp, dict[str, str]] = {}
    for column in wide.columns:
        parsed = parse_column(column)
        if parsed:
            field, month = parsed
            blocks.setdefault(month, {})[field] = column
    ids = wide[[c for c in IDS if c in wide.columns]]
    frames = []
    for month in sorted(blocks):
        cols = blocks[month]
        frame = ids.copy()
        frame["month"] = month
        for field in FIELDS.values():
            frame[field] = wide[cols[field]] if field in cols else ""
        frames.append(frame)
    long = pd.concat(frames, ignore_index=True)
    for field in ("price", "replacement_price", "quantity"):
        long[field] = pd.to_numeric(long[field].str.replace(",", ".", regex=False), errors="coerce")
    long.loc[long["price"] <= 0, "price"] = np.nan
    long.loc[long["replacement_price"] <= 0, "replacement_price"] = np.nan
    long["replacement_accepted"] = long["replacement_accepted"].str.strip().str.upper().eq("SI")
    long["collected"] = long["collected"].str.strip().eq("1")
    long["unit"] = long["unit"].str.strip()
    return long


# CPI divisions of the 2023 basket, numbered as in the BDE's division series
# (F074.IPC.IND.DIV<n>0000.2023.C.M); names are the catalog's titles.
DIVISIONS = {
    1: ("Alimentos y bebidas no alcohólicas", "Food and non-alcoholic beverages"),
    2: ("Bebidas alcohólicas y tabaco", "Alcoholic beverages and tobacco"),
    3: ("Vestuario y calzado", "Clothing and footwear"),
    4: ("Vivienda y servicios básicos", "Housing and utilities"),
    5: ("Equipamiento y mantención del hogar", "Household equipment and maintenance"),
    6: ("Salud", "Health"),
    7: ("Transporte", "Transport"),
    8: ("Información y comunicación", "Information and communication"),
    9: ("Recreación, deportes y cultura", "Recreation, sport and culture"),
    10: ("Educación", "Education"),
    11: ("Restaurantes y alojamiento", "Restaurants and accommodation"),
    12: ("Seguros y servicios financieros", "Insurance and financial services"),
    13: ("Bienes y servicios diversos", "Miscellaneous goods and services"),
}


def division_number(value) -> float:
    """The microdata's DIVISION code as a number (it may come as "01", 1 or "1.0")."""
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    return float(number) if pd.notna(number) else np.nan


def comparable_pairs(long: pd.DataFrame) -> pd.DataFrame:
    """Quotes that can be compared with the same outlet and variety a month earlier, with their price change in
    percent (``change``).

    A quote is comparable when the outlet and variety were collected in both months, both
    prices are positive, quantity and unit did not change, and no non-comparable
    replacement price was recorded this month."""
    data = long.sort_values(QUOTE + ["month"]).reset_index(drop=True)
    previous = data.groupby(QUOTE, sort=False)[["price", "collected", "quantity", "unit", "month"]].shift(1)
    comparable = (
        data["collected"] & previous["collected"].fillna(False).astype(bool)
        & data["price"].notna() & previous["price"].notna()
        & data["replacement_price"].isna()
        & (data["quantity"] == previous["quantity"]) & (data["unit"] == previous["unit"])
        & (data["month"] == previous["month"] + pd.DateOffset(months=1))
    )
    pairs = data[comparable].assign(prev=previous.loc[comparable, "price"])
    pairs["change"] = (pairs["price"] / pairs["prev"] - 1) * 100
    return pairs


def product_code(row) -> str:
    """'1.1.1.1.1' from the microdata's DIVISION..PRODUCTO codes, as in INE's CPI table; '' when one is not numeric."""
    parts = []
    for column in ("DIVISION", "GRUPO", "CLASE", "SUBCLASE", "PRODUCTO"):
        number = pd.to_numeric(pd.Series([row[column]]), errors="coerce").iloc[0]
        if pd.isna(number):
            return ""
        parts.append(str(int(number)))
    return ".".join(parts)


STICKY_MONTHS = 4.3  # as in the Atlanta Fed's sticky-price CPI: prices that last longer than this are sticky


def product_frequency(long: pd.DataFrame) -> pd.DataFrame:
    """For each CPI product in the microdata: comparable quotes pooled over all months, the share whose price changed
    (the monthly frequency of price changes, unweighted) and the implied average duration of a price,
    -1 / ln(1 - frequency) months."""
    pairs = comparable_pairs(long)
    levels = ["DIVISION", "GRUPO", "CLASE", "SUBCLASE", "PRODUCTO"]
    rows = []
    for key, group in pairs.groupby(levels, sort=True):
        changed = float((group["change"].abs() > 1e-9).mean())
        names = group["Glosa_Producto"].dropna() if "Glosa_Producto" in group else pd.Series(dtype=str)
        duration = float("inf") if changed <= 0 else (0.0 if changed >= 1 else -1 / np.log(1 - changed))
        rows.append({
            "code": product_code(dict(zip(levels, key))),
            "name": names.mode().iloc[0].strip() if len(names) else "",
            "quotes": len(group),
            "frequency": round(changed * 100, 3),
            "duration_months": round(duration, 3) if np.isfinite(duration) else np.nan,
        })
    return pd.DataFrame(rows, columns=["code", "name", "quotes", "frequency", "duration_months"])


def price_changes(long: pd.DataFrame, by: str | None = None) -> pd.DataFrame:
    """Monthly share of comparable price quotes that changed, rose or fell, and the size of changes.

    Comparable quotes as in ``comparable_pairs``. Unweighted: every quote counts once.
    With ``by`` (an id column such as "DIVISION"), one row per group and month, with the
    group's code in a lower-case column and its most common product name in ``example``.
    """
    pairs = comparable_pairs(long)
    keys = [by, "month"] if by else ["month"]
    rows = []
    for key, group in pairs.groupby(keys, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        moved = group[group["change"].abs() > 1e-9]
        row = {"month": key[-1].strftime("%Y-%m-%d")}
        if by:
            row[by.lower()] = key[0]
            names = group["Glosa_Producto"].dropna() if "Glosa_Producto" in group else pd.Series(dtype=str)
            row["example"] = names.mode().iloc[0] if len(names) else ""
        row.update({
            "quotes": len(group),
            "share_changed": round(len(moved) / len(group) * 100, 2),
            "share_up": round((moved["change"] > 0).sum() / len(group) * 100, 2),
            "share_down": round((moved["change"] < 0).sum() / len(group) * 100, 2),
            "median_change_pct": round(float(moved["change"].median()), 2) if len(moved) else np.nan,
            "median_abs_change_pct": round(float(moved["change"].abs().median()), 2) if len(moved) else np.nan,
        })
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- CPI by product

# CUADROS ESTADÍSTICOS > Base anual 2023=100 on the CPI page: "IPC CSV" holds every level of the
# 2023-basket CPI (general, division, group, class, subclass, product) by month since January 2024,
# with weights, indices, changes and contributions. Semicolons, decimal commas.
CPI_TABLES_2023_FOLDER = "087b5b71-8954-4239-bd56-a73c1d8b24f4"
CPI_PRODUCTS_TITLE = "IPC CSV"
CPI_PRODUCTS_URL = ("https://www.ine.gob.cl/docs/default-source/índice-de-precios-al-consumidor/cuadros-estadisticos/"
                    "base-anual-2023_100/series-de-tiempo/ipc_base_20237baa955a44fe4eada201c196338fb3be.csv")
_PRODUCT_COLUMNS = {"ano": "year", "mes": "month_number", "division": "division", "grupo": "group", "clase": "class",
                    "subclase": "subclass", "producto": "product", "glosa": "name", "ponderacion": "weight",
                    "indice": "index", "variacion mensual (%)": "mom", "variacion 12 meses (%)": "yoy"}


def products_url(session: requests.Session, store: VintageStore | None = None) -> str:
    """The current product-level CPI table, as INE lists it; the known address if the listing fails."""
    try:
        files = list_folder(CPI_PAGE, CPI_TABLES_2023_FOLDER, session, store)["documento"]
    except (requests.RequestException, ValueError):
        return CPI_PRODUCTS_URL
    for item in files:
        if item.get("Titulo", "").strip().lower() == CPI_PRODUCTS_TITLE.lower() and item.get("Url"):
            return https(item["Url"])
    return CPI_PRODUCTS_URL


def _fold_name(text: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in normalized if not unicodedata.combining(c)).strip().lower()


def read_cpi_table(data: bytes) -> pd.DataFrame:
    """INE's 2023-basket CPI table: one row per item and month, with its level and code."""
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    frame = pd.read_csv(io.StringIO(text), sep=";", decimal=",", dtype=str, keep_default_na=False)
    frame = frame.rename(columns={c: _PRODUCT_COLUMNS[_fold_name(c)] for c in frame.columns
                                  if _fold_name(c) in _PRODUCT_COLUMNS})
    missing = {"year", "month_number", "product", "name", "weight", "index"} - set(frame.columns)
    if missing:
        raise ValueError(f"CPI table: missing columns {sorted(missing)}")
    for column in ("weight", "index", "mom", "yoy"):
        if column in frame:
            frame[column] = pd.to_numeric(frame[column].str.replace(",", ".", regex=False), errors="coerce")
    frame["month"] = pd.to_datetime(frame["year"].str.strip() + "-" + frame["month_number"].str.strip().str.zfill(2) + "-01",
                                    errors="coerce")
    levels = ["division", "group", "class", "subclass", "product"]
    parts = frame[levels].apply(lambda col: col.str.strip())
    frame["level"] = parts.apply(lambda row: next((lvl for lvl in reversed(levels) if row[lvl]), "general"), axis=1)
    frame["code"] = parts.apply(lambda row: ".".join(row[lvl] for lvl in levels if row[lvl]), axis=1)
    return frame.dropna(subset=["month"])


def cpi_products(table: pd.DataFrame) -> pd.DataFrame:
    """Product rows only: month, code, name, weight (% of the basket) and index (2023 = 100)."""
    out = table.loc[table["level"] == "product", ["month", "code", "name", "weight", "index"]].copy()
    out["name"] = out["name"].str.strip()
    return out.sort_values(["month", "code"]).reset_index(drop=True)


def weighted_quantile_mean(values: np.ndarray, weights: np.ndarray, trim: float) -> float:
    """Weighted mean after dropping ``trim`` of the total weight at each end (boundary items count in part)."""
    order = np.argsort(values, kind="stable")
    x, w = values[order], weights[order] / weights.sum()
    upper = np.cumsum(w)
    lower = upper - w
    kept = np.clip(np.minimum(upper, 1 - trim) - np.maximum(lower, trim), 0, None)
    return float((x * kept).sum() / kept.sum())


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    """The value at which the cumulative weight first reaches half (the midpoint when it lands exactly on it)."""
    order = np.argsort(values, kind="stable")
    x, w = values[order], weights[order] / weights.sum()
    cumulative = np.cumsum(w)
    i = int(np.searchsorted(cumulative, 0.5 - 1e-12))
    if abs(cumulative[i] - 0.5) < 1e-9 and i + 1 < len(x):
        return float((x[i] + x[i + 1]) / 2)
    return float(x[i])


def underlying(products: pd.DataFrame, trim: float = 0.10, threshold: float = 3.0, min_products: int = 50) -> pd.DataFrame:
    """Trend measures of 12-month inflation across the products of the 2023 basket.

    Each product's 12-month change is weighted by its basket weight times its index a year
    earlier, the weights under which the weighted mean of the changes is the headline 12-month
    change. Returns, by month: that mean (a check against INE's headline), the weighted median,
    the mean trimmed by ``trim`` of the weight at each end, and the share of the basket whose
    price rose more than ``threshold`` percent over 12 months.
    """
    wide_index = products.pivot_table(index="month", columns="code", values="index")
    weights = products.groupby("code")["weight"].last()
    rows = []
    for month in wide_index.index:
        before = month - pd.DateOffset(months=12)
        if before not in wide_index.index:
            continue
        now, then = wide_index.loc[month], wide_index.loc[before]
        ok = now.notna() & then.notna() & (then > 0) & weights.reindex(now.index).notna()
        if ok.sum() < min_products:
            continue
        change = (now[ok] / then[ok] - 1).to_numpy() * 100
        w = (weights.reindex(now.index)[ok] * then[ok]).to_numpy()
        mean = float((change * w).sum() / w.sum())
        median = weighted_median(change, w)
        rows.append({"month": month.strftime("%Y-%m-%d"), "products": int(ok.sum()), "mean": mean, "median": median,
                     "trimmed_mean": weighted_quantile_mean(change, w, trim),
                     "share_above_threshold": float(w[change > threshold].sum() / w.sum() * 100),
                     "dispersion": float(np.sqrt((w * (change - mean) ** 2).sum() / w.sum())),
                     "skew": mean - median})
    return pd.DataFrame(rows, columns=["month", "products", "mean", "median", "trimmed_mean", "share_above_threshold",
                                       "dispersion", "skew"])


# ---------------------------------------------------------------- ENE tables

# The ENE's statistical tables (CUADROS ESTADÍSTICOS on the employment and informality pages) are
# workbooks with one sheet per region and sex; the national sheet for both sexes is "AS". Rows are
# moving quarters: "Año" is the year of the quarter's middle month (Nov - Ene 2010 is November 2010
# to January 2011) and every value has a "nota" column beside it (a: not very reliable, b: not
# reliable). Levels are in thousands of people and rates in percent. Quarters are dated here by
# their last month, as the BDE dates the ENE series it republishes.
ENE_PAGE = "https://www.ine.gob.cl/estadisticas-por-tema/mercado-laboral/ocupacion-y-desocupacion"
ENE_TABLES_FOLDER = "0aa7885f-6806-4ddc-a6b5-77bd3b2e0257"
INFORMALITY_PAGE = "https://www.ine.gob.cl/estadisticas-por-tema/mercado-laboral/informalidad-laboral"
INFORMALITY_TABLES_FOLDER = "d10ec6a1-0473-4ae4-99d8-6202b978455d"
ENE_FILES = {
    # key: (page, folder, title as INE lists it, folder in the file's address, known address)
    "underutilization": (ENE_PAGE, ENE_TABLES_FOLDER, "Serie: Indicadores complementarios a la tasa de desocupación",
                         "series-vigentes",
                         "https://www.ine.gob.cl/docs/default-source/ocupacion-y-desocupacion/cuadros-estadisticos/"
                         "series-vigentes/complementarios.xlsx"),
    "informality": (INFORMALITY_PAGE, INFORMALITY_TABLES_FOLDER, "Serie: Informalidad laboral y tasa de ocupación informal",
                    "proyecciones_censo_2017",
                    "https://www.ine.gob.cl/docs/default-source/informalidad-y-condiciones-laborales/cuadros-estadisticos/"
                    "proyecciones_censo_2017/informalidad_tasas.xlsx"),
    "sectors": (INFORMALITY_PAGE, INFORMALITY_TABLES_FOLDER,
                "Serie: Informalidad laboral por rama de actividad económica de la empresa que paga", "proyecciones_censo_2017",
                "https://www.ine.gob.cl/docs/default-source/informalidad-y-condiciones-laborales/cuadros-estadisticos/"
                "proyecciones_censo_2017/informalidad_rama.xlsx"),
    "hours": (ENE_PAGE, ENE_TABLES_FOLDER, "Serie: Indicadores relacionados con horas trabajadas", "series-vigentes",
              "https://www.ine.gob.cl/docs/default-source/ocupacion-y-desocupacion/cuadros-estadisticos/"
              "series-vigentes/horas.xlsx"),
    "ages": (ENE_PAGE, ENE_TABLES_FOLDER, "Serie: Indicadores principales de empleo por tramo etario", "series-vigentes",
             "https://www.ine.gob.cl/docs/default-source/ocupacion-y-desocupacion/cuadros-estadisticos/"
             "series-vigentes/indicadores_principales_edad.xlsx"),
}
# Column headers (folded: lower case, no accents, spaces collapsed) by prefix, most specific first.
UNDERUTILIZATION_COLUMNS = [
    ("fuerza de trabajo (ft)", "labor_force"),
    ("personas ocupadas (o)", "employed"),
    ("personas desocupadas (do)", "unemployed"),
    ("personas iniciadoras disponibles", "available_starters"),
    ("personas ocupados/as que trabajan a tiempo parcial", "involuntary_part_time"),
    ("personas ocupados/as que buscaron", "employed_searching"),
    ("fuerza de trabajo potencial", "potential_labor_force"),
    ("fuerza de trabajo ampliada", "extended_labor_force"),
    ("tasa de desocupacion con iniciadores", "su1"),
    ("tasa de desocupacion", "unemployment_rate"),
    ("tasa de presion laboral", "labor_pressure_rate"),
    ("tasa combinada de desocupacion y tiempo", "su2"),
    ("tasa combinada de desocupacion y fuerza", "su3"),
    ("tasa global de subutilizacion", "su4"),
]
INFORMALITY_COLUMNS = [
    ("ambos sexos (formales)", "formal"),
    ("ambos sexos (informales)", "informal"),
    ("hombres (formales)", "formal_men"),
    ("hombres (informales)", "informal_men"),
    ("mujeres (formales)", "formal_women"),
    ("mujeres (informales)", "informal_women"),
    ("ambos sexos tasa de ocupacion informal", "informality_rate"),
    ("hombres tasa de ocupacion informal", "informality_rate_men"),
    ("mujeres tasa de ocupacion informal", "informality_rate_women"),
]


# Sheet codes of the regional tables (ISO 3166-2:CL, as INE names the tabs), north to south.
ENE_REGION_SHEETS = ["AP", "TA", "AN", "AT", "CO", "VA", "RM", "LI", "ML", "NB", "BI", "AR", "LR", "LL", "AI", "MA"]

HOURS_COLUMNS = [
    ("poblacion ocupada", "employed"),
    ("personas ocupadas que declararon horas", "employed_reporting_hours"),
    ("promedio de horas efectivas trabajadas a la semana (incluyendo", "hours_effective"),
    ("promedio de horas efectivas trabajadas a la semana (excluyendo", "hours_effective_present"),
    ("promedio de horas habitualmente", "hours_usual"),
]

# The age table has one sheet per age group, national, both sexes.
AGE_SHEETS = ["15-24", "25-34", "35-44", "45-54", "55-64", "65-Más"]
AGE_COLUMNS = [
    ("poblacion en edad de trabajar", "population"),
    ("fuerza de trabajo (total)", "labor_force"),
    ("poblacion ocupada", "employed"),
    ("tasa de ocupacion", "employment_rate"),
    ("tasa de participacion", "participation_rate"),
]


class LayoutError(ValueError):
    """An INE table no longer looks the way the reader expects."""


def ene_file_url(key: str, session: requests.Session, store: VintageStore | None = None) -> str:
    """The current address of one ENE workbook, as INE lists it; the known address if the listing fails."""
    page, folder, title, path_part, known = ENE_FILES[key]
    try:
        files = list_folder(page, folder, session, store)["documento"]
    except (requests.RequestException, ValueError):
        return known
    wanted = _fold_name(title)
    for item in files:
        url = item.get("Url") or ""
        if _fold_name(item.get("Titulo", "")) == wanted and f"/{path_part}/" in url:
            return https(url)
    return known


def _fold_header(text) -> str:
    return re.sub(r"\s+", " ", _fold_name("" if pd.isna(text) else text)).strip()


def quarter_end(year, quarter: str) -> pd.Timestamp:
    """Last month of a moving quarter labelled like INE's ENE tables ("Nov - Ene" in 2010 ends in January 2011)."""
    first = MONTHS.get(_fold_name(str(quarter)).split("-")[0].strip())
    if first is None:
        raise LayoutError(f"unknown quarter label {quarter!r}")
    middle = pd.Timestamp(year=int(year), month=first % 12 + 1, day=1)
    return middle + pd.DateOffset(months=1)


def _ene_sheet(data: bytes, sheet: str):
    """(raw sheet, header row, folded header names, folded units) of one ENE sheet."""
    raw = pd.read_excel(io.BytesIO(data), sheet_name=sheet, header=None)
    first = raw.iloc[:, 0].map(_fold_header)
    header_rows = first.index[first == "ano"]
    if len(header_rows) == 0:
        raise LayoutError(f"sheet {sheet!r}: no header row starting with 'Año'")
    header = int(header_rows[0])
    names = [_fold_header(v) for v in raw.iloc[header]]
    units = [_fold_header(v) for v in raw.iloc[header + 1]] if header + 1 < len(raw) else []
    return raw, header, names, units


def _value_column(names, units, i: int, sheet: str, what: str) -> int:
    """Each header spans a "nota" column and the value column to its right."""
    if i + 1 >= len(units) or units[i] != "nota" or units[i + 1] not in ("en miles", "tasa (%)", "en horas"):
        raise LayoutError(f"sheet {sheet!r}: column {what!r} is not a 'nota' and value pair")
    return i + 1


def _quarter_rows(raw: pd.DataFrame, header: int, sheet: str) -> tuple[pd.DataFrame, list[pd.Timestamp]]:
    body = raw.iloc[header + 2:]
    years = pd.to_numeric(body.iloc[:, 0], errors="coerce")
    labels = body.iloc[:, 1].astype(str)
    rows = body[years.notna() & labels.str.contains("-")]
    if rows.empty:
        raise LayoutError(f"sheet {sheet!r}: no data rows")
    months = [quarter_end(y, q) for y, q in zip(rows.iloc[:, 0], rows.iloc[:, 1])]
    stamps = pd.Series(months)
    if stamps.duplicated().any() or not stamps.is_monotonic_increasing:
        raise LayoutError(f"sheet {sheet!r}: quarters are not in order")
    if (stamps.diff().dropna().dt.days > 31).any():
        raise LayoutError(f"sheet {sheet!r}: a month is missing")
    return rows, months


def read_moving_quarters(data: bytes, columns: list[tuple[str, str]], sheet: str = "AS") -> pd.DataFrame:
    """One ENE sheet as a frame: month (end of the moving quarter) and one column per known header.

    Raises LayoutError if the header row, any expected column, or the dates are not where they should be.
    """
    raw, header, names, units = _ene_sheet(data, sheet)
    picked: dict[str, int] = {}
    for prefix, key in columns:
        for i, name in enumerate(names):
            if i >= 2 and name.startswith(prefix) and i + 1 not in picked.values():
                picked[key] = _value_column(names, units, i, sheet, prefix)
                break
        else:
            raise LayoutError(f"sheet {sheet!r}: no column starting with {prefix!r}")
    rows, months = _quarter_rows(raw, header, sheet)
    out = pd.DataFrame({"month": months})
    for key, i in picked.items():
        out[key] = pd.to_numeric(rows.iloc[:, i], errors="coerce").to_numpy()
    return out


# Sections of CIIU Rev. 4 as the informality-by-sector table names them (folded prefixes), with short labels.
SECTORS = [
    ("agricultura", "agriculture", "Agropecuario y pesca", "Agriculture and fishing"),
    ("explotacion de minas", "mining", "Minería", "Mining"),
    ("industrias manufactureras", "manufacturing", "Industria manufacturera", "Manufacturing"),
    ("suministro de electricidad", "electricity", "Electricidad y gas", "Electricity and gas"),
    ("suministro de agua", "water", "Agua y residuos", "Water and waste"),
    ("construccion", "construction", "Construcción", "Construction"),
    ("comercio", "commerce", "Comercio", "Retail and wholesale trade"),
    ("transporte", "transport", "Transporte y almacenamiento", "Transport and storage"),
    ("actividades de alojamiento", "accommodation", "Alojamiento y comidas", "Accommodation and food"),
    ("informacion y comunicaciones", "information", "Información y comunicaciones", "Information and communications"),
    ("actividades financieras", "finance", "Finanzas y seguros", "Finance and insurance"),
    ("actividades inmobiliarias", "real_estate", "Inmobiliarias", "Real estate"),
    ("actividades profesionales", "professional", "Servicios profesionales", "Professional services"),
    ("actividades de servicios administrativos", "administrative", "Servicios administrativos", "Administrative services"),
    ("administracion publica", "public_administration", "Administración pública", "Public administration"),
    ("ensenanza", "education", "Enseñanza", "Education"),
    ("actividades de atencion de la salud", "health", "Salud y asistencia social", "Health and social work"),
    ("actividades artisticas", "arts", "Arte y entretenimiento", "Arts and recreation"),
    ("otras actividades de servicios", "other_services", "Otros servicios", "Other services"),
    ("actividades de los hogares", "households", "Hogares como empleadores", "Households as employers"),
    ("actividades de organizaciones", "extraterritorial", "Organismos extraterritoriales", "Extraterritorial bodies"),
    ("no sabe", "unknown", "No sabe o no responde", "Not known"),
    ("total de personas ocupadas", "total", "Total", "Total"),
]


def read_sector_table(data: bytes, sheet: str = "AS") -> pd.DataFrame:
    """INE's informality-by-sector table, long: month, sector (a key of SECTORS), formal and informal employed
    in thousands. Raises LayoutError if a sector is missing or unknown."""
    raw, header, names, units = _ene_sheet(data, sheet)
    found: dict[tuple[str, str], int] = {}
    for i, name in enumerate(names):
        match = re.match(r"^(.*?)\s*\((formales|informales)\)", name)
        if i < 2 or not match:
            continue
        label, kind = match.group(1), "formal" if match.group(2) == "formales" else "informal"
        key = next((k for prefix, k, _, _ in SECTORS if label.startswith(prefix)), None)
        if key is None:
            raise LayoutError(f"sheet {sheet!r}: unknown sector {label!r}")
        found[(key, kind)] = _value_column(names, units, i, sheet, label)
    missing = [(k, kind) for _, k, _, _ in SECTORS for kind in ("formal", "informal") if (k, kind) not in found]
    if missing:
        raise LayoutError(f"sheet {sheet!r}: missing sector columns {missing[:4]}")
    rows, months = _quarter_rows(raw, header, sheet)
    frames = []
    for _, key, _, _ in SECTORS:
        frames.append(pd.DataFrame({
            "month": months, "sector": key,
            "formal": pd.to_numeric(rows.iloc[:, found[(key, "formal")]], errors="coerce").to_numpy(),
            "informal": pd.to_numeric(rows.iloc[:, found[(key, "informal")]], errors="coerce").to_numpy(),
        }))
    return pd.concat(frames, ignore_index=True)


def read_age_table(data: bytes) -> pd.DataFrame:
    """INE's main employment indicators by age group, long: month, age (sheet name), population aged 15 and over in
    the group, labor force and employed (thousands), employment and participation rates (percent)."""
    frames = []
    for sheet in AGE_SHEETS:
        frame = read_moving_quarters(data, AGE_COLUMNS, sheet=sheet)
        frame.insert(1, "age", sheet)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def age_adjusted(table: pd.DataFrame, base_year: int = 2019) -> pd.DataFrame:
    """Participation and employment rates with the age structure of ``base_year`` held fixed, beside the actual rates.

    Each group's rate (labor force or employed over its population) is weighted by the group's average share of the
    population aged 15 and over in the base year; the actual rate weights by the current shares.
    """
    wide = {k: table.pivot(index="month", columns="age", values=k) for k in ("population", "labor_force", "employed")}
    population = wide["population"]
    base = population[population.index.year == base_year]
    if base.empty:
        raise ValueError(f"no {base_year} data for the age weights")
    weights = (base.div(base.sum(axis=1), axis=0)).mean()
    participation = wide["labor_force"] / population
    employment = wide["employed"] / population
    return pd.DataFrame({
        "participation": wide["labor_force"].sum(axis=1) / population.sum(axis=1) * 100,
        "participation_adjusted": (participation * weights).sum(axis=1, min_count=len(weights)) * 100,
        "employment": wide["employed"].sum(axis=1) / population.sum(axis=1) * 100,
        "employment_adjusted": (employment * weights).sum(axis=1, min_count=len(weights)) * 100,
    }).dropna()


def underutilization_rates(levels: pd.DataFrame) -> pd.DataFrame:
    """INE's four underutilization rates rebuilt from the levels (thousands of people).

    SU1 adds available starters to the unemployed (over the labor force plus starters); SU2 adds
    involuntary part-time workers; SU3 adds the potential labor force (over the extended labor force,
    which is the labor force plus starters and the potential labor force); SU4 adds both.
    """
    do, ids = levels["unemployed"], levels["available_starters"]
    ft, fta = levels["labor_force"], levels["extended_labor_force"]
    tpi, ftp = levels["involuntary_part_time"], levels["potential_labor_force"]
    return pd.DataFrame({
        "month": levels["month"],
        "unemployment_rate": do / ft * 100,
        "su1": (do + ids) / (ft + ids) * 100,
        "su2": (do + ids + tpi) / (ft + ids) * 100,
        "su3": (do + ids + ftp) / fta * 100,
        "su4": (do + ids + tpi + ftp) / fta * 100,
    })
