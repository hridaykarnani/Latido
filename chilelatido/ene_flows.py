"""Labor market flows from INE's ENE microdata: how many people move between employment, unemployment and
inactivity from one quarter to the next.

INE publishes one database per moving quarter (BASES DE DATOS on the employment page, a folder per year; CSV and
Stata files named "ENE <year> <central month> <initials>", for example "ENE 2026 09 ASO" for August–October). Each
person carries a unique identifier (``idrph``) and dwellings stay in the sample for six consecutive quarters, so the
same people can be found three months later. ``activ`` is the activity status (1 employed, 2 unemployed, 3 outside
the labor force), ``fact_cal`` the calibrated weight and ``edad`` the age (codebook "Libro de Códigos Base ENE
2020 - 2026").

Transition rates use the people aged 15 and over found in both quarters, weighted by the first quarter's factor:
rate(i → j) = weight of those in state i who are in state j three months later / weight of those in state i. They are
not adjusted for attrition, so their levels are approximate; their changes over time are the signal.
"""

from __future__ import annotations

import io
import re

import pandas as pd

from chilelatido.calendar import _fold

DATABASES_FOLDER = "83b8e18c-5d25-4229-8289-8882d4f21478"  # BASES DE DATOS on the employment page
STATES = {1: "E", 2: "U", 3: "N"}
COLUMNS = ["idrph", "activ", "fact_cal", "edad"]
OPTIONAL = ["sexo"]  # 1 man, 2 woman
TITLE = re.compile(r"ene\s+(\d{4})\s+(\d{1,2})\s+([a-z]{3})", re.I)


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


def transitions(before: pd.DataFrame, after: pd.DataFrame, sex: int | None = None) -> dict:
    """Weighted transition rates between employment (E), unemployment (U) and inactivity (N), %, for the people aged
    15 and over in ``before`` found again in ``after`` (only men, 1, or women, 2, with ``sex``); plus the weighted share
    of them that was found."""
    first = before[(before["edad"] >= 15) & before["activ"].isin(STATES)].drop_duplicates("idrph")
    if sex is not None:
        first = first[first["sexo"] == sex] if "sexo" in first else first.iloc[0:0]
    second = after[after["activ"].isin(STATES)].drop_duplicates("idrph")[["idrph", "activ"]]
    matched = first.merge(second, on="idrph", suffixes=("", "_after"))
    out = {"matched_share": float(matched["fact_cal"].sum() / first["fact_cal"].sum() * 100) if len(first) else float("nan"),
           "people_matched": int(len(matched))}
    for i, a in STATES.items():
        start = matched[matched["activ"] == i]
        total = float(start["fact_cal"].sum())
        for j, b in STATES.items():
            if i == j:
                continue
            moved = float(start.loc[start["activ_after"] == j, "fact_cal"].sum())
            out[f"{a.lower()}_to_{b.lower()}"] = moved / total * 100 if total else float("nan")
    return out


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
