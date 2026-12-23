"""Download INE's ENE tables on labor underutilization and informality, archive them, and write tidy CSVs.

Usage:  python scripts/pull_ine_ene.py
Runs in the bde workflow with the morning pull (and task ene). Writes, for the whole country:
  data/ine/ene_underutilization.csv  month (end of the moving quarter), levels in thousands (labor force,
                                     employed, unemployed, available starters, involuntary part-time,
                                     potential and extended labor force) and INE's rates (unemployment,
                                     labor pressure, SU1 to SU4), in percent
  data/ine/ene_informality.csv       month, formal and informal employment in thousands (total, men,
                                     women) and the informal employment rates
  data/ine/ene_informality_regions.csv  month, region (INE's sheet code), formal, informal and the informal
                                     employment rate, for the 16 regions
  data/ine/ene_sectors.csv           month, sector (CIIU Rev. 4 section, keys in chilelatido.ine.SECTORS), formal
                                     and informal employed in thousands, by the sector of the firm that pays
  data/ine/ene_hours.csv             month, employed, those who reported hours (thousands) and average weekly
                                     hours: effective (with and without absent workers) and usual
  data/ine/ene_ages.csv              month, age group, population aged 15 and over in it, labor force and employed
                                     (thousands), employment and participation rates
  data/ine/ene_source.json           which files they came from
A workbook is not parsed again when it has not changed. Unadjusted moving quarters: compare a
quarter with the same quarter a year earlier.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from chilelatido.ine import (  # noqa: E402
    ENE_REGION_SHEETS,
    HOURS_COLUMNS,
    INFORMALITY_COLUMNS,
    UNDERUTILIZATION_COLUMNS,
    LayoutError,
    ene_file_url,
    read_age_table,
    read_moving_quarters,
    read_sector_table,
    underutilization_rates,
)
from chilelatido.vintage import VintageStore  # noqa: E402
from chilelatido.web import USER_AGENT, check_url  # noqa: E402

OUT = ROOT / "data" / "ine"
STATE = OUT / "ene_source.json"
FORMAT = 5  # bump to rewrite the CSVs from unchanged workbooks (2: full precision; 3: regional informality; 4: sectors,
# hours; 5: ages)
REGIONS_OUT = OUT / "ene_informality_regions.csv"
TABLES = {
    "underutilization": (lambda data: read_moving_quarters(data, UNDERUTILIZATION_COLUMNS), OUT / "ene_underutilization.csv"),
    "informality": (lambda data: read_moving_quarters(data, INFORMALITY_COLUMNS), OUT / "ene_informality.csv"),
    "sectors": (read_sector_table, OUT / "ene_sectors.csv"),
    "hours": (lambda data: read_moving_quarters(data, HOURS_COLUMNS), OUT / "ene_hours.csv"),
    "ages": (read_age_table, OUT / "ene_ages.csv"),
}


def check(key: str, frame) -> list[str]:
    """Consistency checks within INE's own table; returns problems (empty when fine)."""
    problems = []
    if key == "underutilization":
        rebuilt = underutilization_rates(frame)
        for rate in ("unemployment_rate", "su1", "su2", "su3", "su4"):
            gap = (rebuilt[rate] - frame[rate]).abs().max()
            if not gap < 0.01:
                problems.append(f"{rate} rebuilt from the levels differs from INE's by up to {gap:.3f} pp")
    elif key == "informality":
        rate = frame["informal"] / (frame["formal"] + frame["informal"]) * 100
        gap = (rate - frame["informality_rate"]).abs().max()
        if not gap < 0.01:
            problems.append(f"informality rate rebuilt from the levels differs from INE's by up to {gap:.3f} pp")
    elif key == "sectors":
        parts = frame[frame["sector"] != "total"].fillna({"formal": 0.0, "informal": 0.0}).groupby("month")[["formal", "informal"]].sum()
        total = frame[frame["sector"] == "total"].set_index("month")[["formal", "informal"]]
        gap = (parts - total).abs().max().max()
        if not gap < 0.5:
            problems.append(f"sectors add up to the total only within {gap:.2f} thousand")
    elif key == "ages":
        rate = frame["labor_force"] / frame["population"] * 100
        gap = (rate - frame["participation_rate"]).abs().max()
        if not gap < 0.01:
            problems.append(f"participation rebuilt from the levels differs from INE's by up to {gap:.3f} pp")
        if frame.groupby("month")["age"].nunique().min() < 6:
            problems.append("a month is missing an age group")
    elif key == "hours":
        hours = frame["hours_effective"].dropna()
        if hours.empty or not hours.between(15, 60).all():
            problems.append("average weekly hours outside 15 to 60")
        if (frame["employed_reporting_hours"] > frame["employed"] + 0.5).any():
            problems.append("more people reporting hours than employed")
    return problems


def regional_informality(data: bytes):
    """The informality table's 16 regional sheets, long: month, region, formal, informal, informality_rate."""
    import pandas as pd

    frames = []
    for sheet in ENE_REGION_SHEETS:
        try:
            frame = read_moving_quarters(data, INFORMALITY_COLUMNS, sheet=sheet)
        except (LayoutError, ValueError) as error:
            print(f"informality, region {sheet}: {error}")
            return None
        frame = frame[["month", "formal", "informal", "informality_rate"]].copy()
        rebuilt = frame["informal"] / (frame["formal"] + frame["informal"]) * 100
        if not (rebuilt - frame["informality_rate"]).abs().max() < 0.01:
            print(f"informality, region {sheet}: the rate does not match its levels")
            return None
        frame.insert(1, "region", sheet)
        frames.append(frame)
    out = pd.concat(frames, ignore_index=True)
    out["month"] = out["month"].dt.strftime("%Y-%m-%d")
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    store = VintageStore(ROOT / "data" / "vintages")
    session = requests.Session()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    status = 0
    for key, (reader, path) in TABLES.items():
        url = check_url(ene_file_url(key, session, store))
        try:
            response = session.get(url, timeout=120, headers={"User-Agent": USER_AGENT})
        except requests.RequestException as error:
            print(f"{key}: download failed ({type(error).__name__}) from {url}")
            status = 1
            continue
        if response.status_code != 200 or len(response.content) < 10_000:
            print(f"{key}: download failed: status {response.status_code}, {len(response.content):,} bytes from {url}")
            status = 1
            continue
        digest = hashlib.sha256(response.content).hexdigest()
        previous = state.get(key, {})
        if previous.get("sha256") == digest and previous.get("format") == FORMAT and path.exists():
            print(f"{key}: unchanged since {previous.get('retrieved_at', '?')} (latest {previous.get('last_month', '?')}).")
            continue
        store.save_bytes("web", f"ine_ene_{key}", response.content, meta={"url": url, "status": response.status_code})
        try:
            frame = reader(response.content)
        except LayoutError as error:
            print(f"{key}: the table's layout changed: {error}")
            status = 1
            continue
        problems = check(key, frame)
        for problem in problems:
            print(f"{key}: {problem}")
        if problems:
            status = 1
            continue
        out = frame.copy()
        out["month"] = out["month"].dt.strftime("%Y-%m-%d")
        out.round(8).to_csv(path, index=False)
        if key == "informality":
            regions = regional_informality(response.content)
            if regions is not None:
                regions.round(8).to_csv(REGIONS_OUT, index=False)
                print(f"informality by region: {regions['region'].nunique()} regions to {regions['month'].max()}")
        first, last_month = frame["month"].min(), frame["month"].max()
        state[key] = {
            "url": url, "sha256": digest, "bytes": len(response.content), "format": FORMAT,
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "first_month": first.strftime("%Y-%m-%d"), "last_month": last_month.strftime("%Y-%m-%d"), "rows": len(frame),
        }
        latest = frame[frame["month"] == last_month]
        if "age" in frame:
            shown = {r["age"]: round(float(r["participation_rate"]), 1) for _, r in latest.iterrows()}
        elif "sector" in frame:
            shown = {r["sector"]: round(float(r["formal"]) + float(r["informal"] if r["informal"] == r["informal"] else 0), 1)
                     for _, r in latest.iterrows() if r["sector"] in ("total", "commerce", "construction", "health")}
        else:
            shown = {k: round(float(v), 2) for k, v in latest.iloc[-1].items() if k != "month"}
        print(f"{key}: {frame['month'].nunique()} moving quarters, {first:%Y-%m} to {last_month:%Y-%m}; latest {shown}")
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
