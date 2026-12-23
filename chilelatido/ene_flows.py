"""Labor market flows from INE's ENE microdata: how many people move between employment, unemployment and
inactivity from one quarter to the next.

INE publishes one database per moving quarter (BASES DE DATOS on the employment page, a folder per year; CSV and
Stata files named "ENE <year> <central month> <initials>", for example "ENE 2026 09 ASO" for August–October). Each
person carries a unique identifier (``idrph``) and dwellings stay in the sample for six consecutive quarters, so the
same people can be found three months later. ``activ`` is the activity status (1 employed, 2 unemployed, 3 outside
the labor force), ``fact_cal`` the calibrated weight and ``edad`` the age (codebook "Libro de Códigos Base ENE
2020 - 2026").

Transition rates use the people aged 15 and over found in both quarters, weighted by the first quarter's factor:
rate(i → j) = weight of those in state i who are in state j three months later / weight of those in state i. About a
third of the sample is not found again (dwellings rotate out, people move or do not answer), so the matched people
need not have the population's mix of states. The ``_adj`` rates correct for that with a margin adjustment: the
weighted 3×3 table of matched people is raked (iterative proportional fitting) until its rows add up to the first
quarter's stocks and its columns to the second quarter's shares, both from the full samples. Flows adjusted this way
reproduce the published employment and unemployment of both quarters; the unadjusted rates are kept for comparison.
"""

from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

from chilelatido.calendar import _fold

DATABASES_FOLDER = "83b8e18c-5d25-4229-8289-8882d4f21478"  # BASES DE DATOS on the employment page
STATES = {1: "E", 2: "U", 3: "N"}
COLUMNS = ["idrph", "activ", "fact_cal", "edad"]
OPTIONAL = ["sexo"]  # 1 man, 2 woman
TITLE = re.compile(r"ene[\s_-]+(\d{4})[\s_-]+(\d{1,2})[\s_-]+([a-z]{3})", re.I)


def parse_title(title: str) -> tuple[int, int] | None:
    """'ENE 2026 09 ASO' -> (2026, 9): the file's year and central month."""
    match = TITLE.search(_fold(title))
    if not match:
        return None
    year, central = int(match.group(1)), int(match.group(2))
    return (year, central) if 1 <= central <= 12 else None


def quarter_end(year: int, central: int) -> pd.Timestamp:
    """The last month of the moving quarter centred on ``central``: the site dates quarters by their last month."""
    return pd.Timestamp(year=year, month=central, day=1) + pd.DateOffset(months=1)


def read_ene_csv(data: bytes) -> pd.DataFrame:
    """The columns flows need, from one ENE CSV (separator and decimal mark detected from the file)."""
    text = data.decode("utf-8-sig", errors="replace")
    header = text.split("\n", 1)[0]
    sep = ";" if header.count(";") > header.count(",") else ","
    names = [c.strip().strip('"').lower() for c in header.split(sep)]
    missing = [c for c in COLUMNS if c not in names]
    if missing:
        raise ValueError(f"ENE database: missing columns {missing}")
    wanted = COLUMNS + OPTIONAL
    frame = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, usecols=lambda c: c.strip().strip('"').lower() in wanted)
    frame.columns = [c.strip().strip('"').lower() for c in frame.columns]
    out = pd.DataFrame({"idrph": frame["idrph"].str.strip()})
    for column in ("activ", "edad") + tuple(c for c in OPTIONAL if c in frame.columns):
        out[column] = pd.to_numeric(frame[column].str.strip(), errors="coerce")
    out["fact_cal"] = pd.to_numeric(frame["fact_cal"].str.strip().str.replace(",", ".", regex=False), errors="coerce")
    return out.dropna(subset=["idrph", "activ", "fact_cal"])


def stock_rates(frame: pd.DataFrame) -> dict:
    """Weighted unemployment and employment rates of one quarter (people aged 15 and over), for checks."""
    adults = frame[frame["edad"] >= 15]
    weight = adults.groupby("activ")["fact_cal"].sum()
    employed, unemployed = float(weight.get(1, 0.0)), float(weight.get(2, 0.0))
    total = float(weight.sum())
    return {"unemployment_rate": unemployed / (employed + unemployed) * 100 if employed + unemployed else float("nan"),
            "employment_rate": employed / total * 100 if total else float("nan")}


def rake(counts: np.ndarray, rows: np.ndarray, columns: np.ndarray, iterations: int = 500,
         tolerance: float = 1e-10) -> np.ndarray:
    """Iterative proportional fitting: scale ``counts`` until its row sums equal ``rows`` and its column sums equal
    ``columns`` rescaled to the same total (the population can change between the two quarters; the adjustment keeps
    the second quarter's shares). Cells that are zero stay zero."""
    rows = np.asarray(rows, dtype=float)
    columns = np.asarray(columns, dtype=float)
    columns = columns * rows.sum() / columns.sum()
    table = np.asarray(counts, dtype=float).copy()
    for _ in range(iterations):
        sums = table.sum(axis=1)
        table *= np.divide(rows, sums, out=np.zeros_like(rows), where=sums > 0)[:, None]
        sums = table.sum(axis=0)
        table *= np.divide(columns, sums, out=np.zeros_like(columns), where=sums > 0)[None, :]
        if np.allclose(table.sum(axis=1), rows, rtol=tolerance, atol=0):
            break
    return table


def transitions(before: pd.DataFrame, after: pd.DataFrame, sex: int | None = None) -> dict:
    """Weighted transition rates between employment (E), unemployment (U) and inactivity (N), %, for the people aged
    15 and over in ``before`` found again in ``after`` (only men, 1, or women, 2, with ``sex``); the same rates after
    the margin adjustment (keys ending in ``_adj``); and the weighted share of the first quarter's people that was
    found."""
    def people(frame):
        frame = frame[(frame["edad"] >= 15) & frame["activ"].isin(STATES)].drop_duplicates("idrph")
        if sex is not None:
            frame = frame[frame["sexo"] == sex] if "sexo" in frame else frame.iloc[0:0]
        return frame

    first, second = people(before), people(after)
    matched = first.merge(after[after["activ"].isin(STATES)].drop_duplicates("idrph")[["idrph", "activ"]],
                          on="idrph", suffixes=("", "_after"))
    out = {"matched_share": float(matched["fact_cal"].sum() / first["fact_cal"].sum() * 100) if len(first) else float("nan"),
           "people_matched": int(len(matched))}
    codes = list(STATES)
    counts = (matched.pivot_table(index="activ", columns="activ_after", values="fact_cal", aggfunc="sum")
              .reindex(index=codes, columns=codes).fillna(0.0).to_numpy())
    rows = first.groupby("activ")["fact_cal"].sum().reindex(codes).fillna(0.0).to_numpy()
    columns = second.groupby("activ")["fact_cal"].sum().reindex(codes).fillna(0.0).to_numpy()
    adjusted = rake(counts, rows, columns) if counts.sum() and columns.sum() else np.full((3, 3), np.nan)
    for x, (i, a) in enumerate(STATES.items()):
        for y, (j, b) in enumerate(STATES.items()):
            if i == j:
                continue
            key = f"{a.lower()}_to_{b.lower()}"
            total = counts[x].sum()
            out[key] = float(counts[x, y] / total * 100) if total else float("nan")
            out[key + "_adj"] = float(adjusted[x, y] / rows[x] * 100) if rows[x] else float("nan")
    return out


MIN_MATCHED = 30.0  # %, pairs in which fewer people are found again are left out (the identifiers did not carry over)


def usable_pairs(table: pd.DataFrame) -> pd.DataFrame:
    """The pairs in which at least MIN_MATCHED% of the first quarter's people were found again. Almost nobody is
    matched from the September–November 2019 database to the December 2019–February 2020 one, so that pair is noise."""
    return table[table["matched_share"] >= MIN_MATCHED]


def with_adjusted(table: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """The usable pairs of the flows table (data/ine/ene_flows.csv) with the margin-adjusted rates in place of the raw
    ones when every row has them (format 3 of scripts/pull_ine_ene_flows.py), and whether it did. The site shows only
    this view."""
    table = usable_pairs(table)
    adjusted = all(f"{k}_adj" in table.columns and table[f"{k}_adj"].notna().all()
                   for k in ("e_to_u", "e_to_n", "u_to_e", "n_to_e"))
    if adjusted:
        table = table.copy()
        for column in [c for c in table.columns if c.endswith("_adj")]:
            table[column[:-4]] = table[column]
    return table, adjusted


def pick_pairs(files: dict[tuple[int, int], str], quarters: int = 8) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """Pairs of databases three months apart: the latest one, and those ending in March, June, September and
    December (central months 2, 5, 8 and 11) for the last ``quarters`` quarters. Oldest first."""
    def back3(key):
        year, central = key
        central -= 3
        if central < 1:
            year, central = year - 1, central + 12
        return year, central

    pairs = [(back3(key), key) for key in sorted(files) if back3(key) in files]
    if not pairs:
        return []
    calendar_ends = [p for p in pairs if p[1][1] in (2, 5, 8, 11)][-quarters:]
    latest = pairs[-1]
    chosen = calendar_ends + ([latest] if latest not in calendar_ends else [])
    return sorted(set(chosen), key=lambda p: p[1])
