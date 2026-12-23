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


def price_changes(long: pd.DataFrame, by: str | None = None) -> pd.DataFrame:
    """Monthly share of comparable price quotes that changed, rose or fell, and the size of changes.

    A quote is comparable when the outlet and variety were collected in both months, both
    prices are positive, quantity and unit did not change, and no non-comparable
    replacement price was recorded this month. Unweighted: every quote counts once.
    With ``by`` (an id column such as "DIVISION"), one row per group and month, with the
    group's code in a lower-case column and its most common product name in ``example``.
    """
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
