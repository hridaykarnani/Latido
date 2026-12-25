"""Pull every BDE series in the registry: archive the raw response, then update tidy files.

For each series the raw response is hashed. If the hash matches the one recorded the last
time the series changed, nothing is written: an identical response adds nothing to the
archive. Otherwise the raw response is saved to the vintage store first, and only then
turned into the tidy CSV. Every run also writes a log of what it saw under
``<vintage root>/_runs/``, so unchanged checks are on record too.

Daily series are pulled from January 1 of the previous year on routine runs, and in full
on ``full`` runs or when no tidy file exists yet; the window is merged into the stored
history. Lower frequencies are always pulled in full: they are small and get revised.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd

from chilelatido.bde import BDEError, InvalidCredentials, InvalidRequest
from chilelatido.tidy import append_arrivals, read_checked, read_meta, read_series, write_checked, write_meta, write_series
from chilelatido.vintage import VintageStore

SOURCE = "bde"
RUN_COLUMNS = ["key", "code", "status", "window_start", "n_obs", "last_date", "raw_sha256", "message"]


@dataclass
class PullOutcome:
    key: str
    code: str
    status: str  # "saved", "unchanged" or "error"
    window_start: str = ""
    n_obs: int = 0
    last_date: str = ""
    raw_sha256: str = ""
    message: str = ""


def payload_digest(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def frequency_of(code: str, catalog_frequency: dict[str, str]) -> str:
    if code in catalog_frequency:
        return catalog_frequency[code]
    return {"D": "DAILY", "M": "MONTHLY", "T": "QUARTERLY", "A": "ANNUAL"}.get(code[-1:], "")


def window_start_for(frequency: str, has_history: bool, full: bool, today: date) -> date | None:
    """Daily series with stored history get a window from January 1 of last year."""
    if frequency == "DAILY" and has_history and not full:
        return date(today.year - 1, 1, 1)
    return None


def merge_window(existing: pd.Series | None, pulled: pd.Series, start: date | None) -> pd.Series:
    """Keep stored history before ``start`` and take everything from ``start`` on from the pull."""
    pulled = pulled.dropna()
    if existing is None or start is None:
        return pulled
    older = existing[existing.index < pd.Timestamp(start)]
    return pd.concat([older, pulled]).sort_index()


def last_seen(before: str, seen: str, after: str, now: str) -> str:
    """When a pull first saw the latest observation: set when the last date moves forward.

    The first pull of a series leaves it empty, because the figure was published before
    the archive began. A later observation sets it to this pull's time; the same last date
    keeps the earlier time; a last date that moves back clears it.
    """
    if not before or not after:
        return ""
    if after > before:
        return now
    if after < before:
        return ""
    return seen if isinstance(seen, str) else ""


def pull_registry(
    client,
    store: VintageStore,
    registry: pd.DataFrame,
    *,
    series_root: str | Path,
    catalog_frequency: dict[str, str] | None = None,
    full: bool = False,
    keys: list[str] | None = None,
    today: date | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> list[PullOutcome]:
    """Pull the registry's BDE rows. Raises InvalidCredentials at once; other errors are logged."""
    catalog_frequency = catalog_frequency or {}
    today = today or clock().date()
    rows = registry[(registry["source"] == "BDE") & (registry["bde_code"].fillna("") != "")]
    if keys:
        unknown = sorted(set(keys) - set(rows["key"]))
        if unknown:
            raise ValueError(f"not BDE keys in the registry: {unknown}")
        rows = rows[rows["key"].isin(keys)]

    meta = read_meta(series_root)
    previous_check = read_checked(series_root)  # the last full check: whatever arrives now was not in the BDE then
    arrivals: list[dict] = []
    outcomes: list[PullOutcome] = []
    for row in rows.itertuples(index=False):
        key, code = row.key, row.bde_code
        frequency = frequency_of(code, catalog_frequency)
        existing = read_series(key, series_root)
        stored_code = str(meta.loc[key, "code"]) if key in meta.index and "code" in meta.columns else ""
        if existing is not None and stored_code not in ("", "nan", code):
            # The registry gave the key a new code: the stored file is another series, so pull it in full and replace it.
            existing = None
        start = window_start_for(frequency, existing is not None, full, today)
        outcome = PullOutcome(key=key, code=code, status="error", window_start=str(start or ""))
        try:
            try:
                result = client.get_series(code, start, None, snapshot=False)
            except InvalidRequest:
                if start is None:
                    raise
                # The API refused the window: fall back to the full history.
                start = None
                outcome.window_start = ""
                outcome.message = "window refused, pulled in full"
                result = client.get_series(code, None, None, snapshot=False)
        except InvalidCredentials:
            raise
        except BDEError as exc:
            outcome.message = str(exc)
            outcomes.append(outcome)
            continue

        digest = payload_digest(result.raw)
        outcome.raw_sha256 = digest
        previous = meta.loc[key, "raw_sha256"] if key in meta.index else ""
        if digest == previous and existing is not None:
            outcome.status = "unchanged"
            outcome.n_obs = len(existing)
            outcome.last_date = existing.index.max().strftime("%Y-%m-%d") if len(existing) else ""
            outcomes.append(outcome)
            continue

        params = {"function": "GetSeries", "timeseries": code}
        if start is not None:
            params["firstdate"] = start.isoformat()
        store.save(SOURCE, code, result.raw, params=params)  # raw first, then transform
        before = meta.loc[key, "last_date"] if key in meta.index else ""
        seen = meta.loc[key, "last_seen"] if key in meta.index and "last_seen" in meta.columns else ""
        merged = merge_window(existing, result.data, start)
        write_series(key, merged, series_root)
        stored = read_series(key, series_root)
        outcome.status = "saved"
        outcome.n_obs = len(stored)
        outcome.last_date = stored.index.max().strftime("%Y-%m-%d") if len(stored) else ""
        meta.loc[key, ["code", "frequency", "title_es", "title_en"]] = [
            code,
            frequency,
            result.title_es,
            result.title_en,
        ]
        meta.loc[key, ["first_date", "last_date", "n_obs"]] = [
            stored.index.min().strftime("%Y-%m-%d") if len(stored) else "",
            outcome.last_date,
            str(outcome.n_obs),
        ]
        stamp = clock().isoformat(timespec="seconds")
        meta.loc[key, ["raw_sha256", "changed_at"]] = [digest, stamp]
        meta.loc[key, "last_seen"] = last_seen(before, seen, outcome.last_date, stamp)
        if before and outcome.last_date > before:  # a new observation reached the BDE since the last pull
            arrivals.append({"key": key, "period": outcome.last_date, "seen_at": stamp, "not_seen_at": previous_check})
        outcomes.append(outcome)

    meta.index.name = "key"
    write_meta(meta.fillna(""), series_root)
    append_arrivals(arrivals, series_root)
    checked = [o for o in outcomes if o.status in ("saved", "unchanged")]
    if not keys and checked:  # a full check of the registry, not a pull of a few keys by hand
        write_checked(clock().isoformat(timespec="seconds"), len(checked),
                      sum(o.status == "saved" for o in outcomes), sum(o.status == "error" for o in outcomes),
                      series_root)
    return outcomes


def write_run_log(outcomes: list[PullOutcome], store: VintageStore, when: datetime) -> Path:
    """One new CSV per run under <vintage root>/_runs/ (never edited afterwards)."""
    directory = Path(store.root) / "_runs"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{when.strftime('%Y%m%dT%H%M%SZ')}_bde.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RUN_COLUMNS)
        writer.writeheader()
        for outcome in outcomes:
            writer.writerow(asdict(outcome))
    return path
