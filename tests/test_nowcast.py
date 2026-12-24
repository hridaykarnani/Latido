"""Offline tests for the next-IMACEC estimate (chilelatido.site.nowcast) and its rebuild in measures/imacec_nowcast.
Every series below is synthetic, made up for the tests: the IMACEC's 12-month changes are an exact linear function of
the model's own variables, so the stage with INE's indices must recover them with no error."""

import importlib.util
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]
LAST = pd.Timestamp("2026-10-01")  # last synthetic IMACEC month
SHARES = {"mining": 0.10, "manufacturing": 0.10, "utilities": 0.03, "commerce": 0.11}


def index_from_changes(changes: pd.Series) -> pd.Series:
    """A monthly index whose 12-month changes (in %) are ``changes``; the first year is flat at 100."""
    months = changes.index
    level = pd.Series(100.0, index=months)
    for i in range(12, len(months)):
        level.iloc[i] = level.iloc[i - 12] * (1 + changes.iloc[i] / 100)
    return level


def write_economy(root: Path, ine_through: pd.Timestamp | None = None, seed: int = 3) -> dict:
    from chilelatido.site.nowcast import business_days

    ine_through = LAST + pd.DateOffset(months=1) if ine_through is None else ine_through
    rng = np.random.default_rng(seed)
    series = root / "series"
    ine_months = pd.date_range("2007-01-01", ine_through, freq="MS")
    growth = {name: pd.Series(rng.normal(2, 4, len(ine_months)), index=ine_months)
              for name in ("min", "man", "util", "ret")}
    for name, key in (("min", "ine_mining_production"), ("man", "ine_manufacturing_production"),
                      ("util", "ine_utilities_production"), ("ret", "ine_retail_activity")):
        write_series(key, index_from_changes(growth[name]), series)
    quarters = pd.date_range("2006-01-01", "2026-07-01", freq="QS")
    write_series("gdp_nominal_q", pd.Series(100.0, index=quarters), series)
    for sector, share in SHARES.items():
        write_series(f"gdp_nominal_{sector}_q", pd.Series(100.0 * share, index=quarters), series)
    # The survey taken in month m+1 asks about month m.
    about = pd.date_range("2007-01-01", LAST + pd.DateOffset(months=1), freq="MS")
    eee = pd.Series(rng.normal(2, 2, len(about)), index=about)
    eee_nm = eee + rng.normal(0, 0.5, len(about))
    write_series("eee_imacec", pd.Series(eee.to_numpy(), index=about + pd.DateOffset(months=1)), series)
    write_series("eee_imacec_nonmining", pd.Series(eee_nm.to_numpy(), index=about + pd.DateOffset(months=1)), series)
    days = business_days(pd.date_range("2006-01-01", about.max(), freq="MS"))
    bdays = (days - days.shift(12)).reindex(about)
    rest = 1 - SHARES["mining"]
    w = {"min": SHARES["mining"] * growth["min"], "man": SHARES["manufacturing"] * growth["man"],
         "util": SHARES["utilities"] * growth["util"], "ret": SHARES["commerce"] * growth["ret"]}
    w = {k: v.reindex(about) for k, v in w.items()}  # missing after ine_through
    nm = pd.Series(0.0, index=about)
    total = pd.Series(0.0, index=about)
    for i, t in enumerate(about):
        lag = nm.iloc[i - 1] if i else 0.0
        nm.iloc[i] = (0.5 + 0.3 * lag + 0.4 * bdays[t] + 0.8 * w["man"][t] / rest + 1.2 * w["util"][t] / rest
                      + 0.9 * w["ret"][t] / rest + 0.2 * eee[t])
        total.iloc[i] = (0.2 + 0.3 * lag + 0.4 * bdays[t] + 1.5 * w["min"][t] + 0.8 * w["man"][t] + 1.2 * w["util"][t]
                         + 0.9 * w["ret"][t] + 0.2 * eee[t])
    write_series("imacec", index_from_changes(total).loc[:LAST], series)
    write_series("imacec_nonmining", index_from_changes(nm).loc[:LAST], series)
    return {"nonmining": nm, "total": total}


def write_calendar(root: Path) -> Path:
    path = root / "calendar.csv"
    pd.DataFrame([
        {"date": "2026-12-31", "time": "09:00", "source": "INE", "category": "",
         "release": "Índice de Producción Industrial (IPI), período noviembre 2026", "url": ""},
        {"date": "2027-01-04", "time": "", "source": "BCCh", "category": "Cuentas Nacionales",
         "release": "IMACEC - noviembre 2026", "url": ""},
    ]).to_csv(path, index=False)
    return path


def load_rebuild():
    path = ROOT / "research" / "imacec_nowcast" / "build.py"
    spec = importlib.util.spec_from_file_location("nowcast_rebuild", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_business_days_leave_out_weekends_and_holidays():
    from chilelatido.site.nowcast import business_days

    days = business_days(pd.date_range("2026-01-01", "2026-02-01", freq="MS"))
    assert days.iloc[0] == 21  # 22 weekdays less New Year's Day, a Thursday in 2026
    assert days.iloc[1] == 20  # February 2026: 20 weekdays, no holidays


def test_the_stage_with_ine_recovers_an_exact_model(tmp_path):
    from chilelatido.site.nowcast import imacec_nowcast

    truth = write_economy(tmp_path)
    n = imacec_nowcast(Data(tmp_path / "series", write_calendar(tmp_path)))
    assert n.month == LAST + pd.DateOffset(months=1)
    assert n.stage() == "ine"
    for target in ("nonmining", "total"):
        assert n.records[(target, "ine")]["mae"] < 1e-6
        assert n.records[(target, "ine")]["n"] == 58  # January 2022 to October 2026
        assert n.estimates[(target, "ine")] == pytest.approx(truth[target][n.month], abs=1e-6)
        assert n.records[(target, "early")]["mae"] > 0.1  # the early stage misses the sector indices
    assert n.ine_day == pd.Timestamp("2026-12-31") and n.imacec_day == pd.Timestamp("2027-01-04")


def test_without_ine_indices_only_the_early_estimate_is_out(tmp_path):
    from chilelatido.site.nowcast import imacec_nowcast, nowcast_panel

    write_economy(tmp_path, ine_through=LAST)
    d = Data(tmp_path / "series", write_calendar(tmp_path))
    n = imacec_nowcast(d)
    assert n.stage() == "early"
    assert np.isnan(n.estimates[("total", "ine")]) and np.isfinite(n.estimates[("total", "early")])
    es, _ = nowcast_panel(d, F(ES))
    assert "estimación temprana" in es.reading and "31 dic 2026" in es.reading and "4 ene 2027" in es.reading
    en, grids = nowcast_panel(d, F(EN))
    assert "early estimate" in en.reading and "Dec 31, 2026" in en.reading
    assert [row[0] for row in grids[0][2]] == ["With INE's indices", "Early", "EEE median", "Last published reading"]
    for text in (es.reading, es.footnote, en.reading, en.footnote, grids[0][3], grids[1][3]):
        assert ";" not in text


def test_site_and_rebuild_agree(tmp_path):
    from chilelatido.site.nowcast import nowcast_measures

    write_economy(tmp_path)
    site = nowcast_measures(Data(tmp_path / "series"))
    rebuilt = load_rebuild().build(tmp_path)
    assert set(site) == set(rebuilt) and len(site) == 14
    for key, value in site.items():
        assert rebuilt[key]["date"] == value["date"], key
        assert rebuilt[key]["value"] == pytest.approx(value["value"], abs=1e-6), key


def test_estimates_are_recorded_once(tmp_path):
    spec = importlib.util.spec_from_file_location("record_nowcast", ROOT / "research" / "imacec_nowcast" / "record_nowcast.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    write_economy(tmp_path)
    out = tmp_path / "nowcast" / "estimates.csv"
    first = module.record(tmp_path, None, out, today="2026-12-31")
    assert len(first) == 4  # two targets, two stages
    assert module.record(tmp_path, None, out, today="2027-01-01") == []
    rows = pd.read_csv(out)
    assert list(rows.columns) == module.FIELDS and set(rows["stage"]) == {"ine", "early"}
    assert all(re.fullmatch(r"-?\d+\.\d{3}", f"{v:.3f}") for v in rows["estimate"])
