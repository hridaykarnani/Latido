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
