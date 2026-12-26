"""Offline tests for the policy rules (Mercados, Reglas de política). Every series below is synthetic, made up for the
tests, and so is the neutral-rate table."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]


def write_inputs(root: Path, neutral_rows=None) -> Path:
    rng = np.random.default_rng(3)
    months = pd.date_range("2005-01-01", "2026-10-01", freq="MS")
    trend = np.exp(np.linspace(0, 0.6, len(months)))
    cycle = 1 + 0.02 * np.sin(np.arange(len(months)) / 9.0)
    write_series("imacec_nonmining_sa", pd.Series(100 * trend * cycle, index=months), root / "series")
    survey = pd.date_range("2015-01-01", "2026-12-01", freq="MS")
    write_series("eee_infl_11m", pd.Series(3 + 0.4 * np.sin(np.arange(len(survey)) / 7.0), index=survey).round(2),
                 root / "series")
    core_months = pd.date_range("2010-01-01", "2026-11-01", freq="MS")
    write_series("cpi_core_sv_yoy", pd.Series(3 + rng.normal(0, 0.5, len(core_months)), index=core_months).round(2),
                 root / "series")
    days = pd.bdate_range("2015-01-02", "2026-12-24")
    tpm = pd.Series(4.5, index=days)
    tpm[days >= "2026-12-16"] = 4.75
    write_series("tpm", tpm, root / "series")
    rows = neutral_rows or [("2016-09-01", 4.0, 4.5, 4.25), ("2019-06-01", 3.75, 4.25, 4.0),
                            ("2025-12-01", 3.75, 4.75, 4.25)]
    path = root / "neutral.csv"
    pd.DataFrame([{"from": a, "low": b, "high": c, "point": p, "document": "synthetic", "url": ""}
                  for a, b, c, p in rows]).to_csv(path, index=False)
    return path


def test_the_rule_is_the_formula_and_the_neutral_steps(tmp_path):
    from chilelatido.site.policy_rules import policy_rules

    path = write_inputs(tmp_path)
    r = policy_rules(Data(tmp_path / "series"), path)
    f = r.frame
    assert f.index[0] == pd.Timestamp("2016-09-01") and r.latest == pd.Timestamp("2026-12-01")
    assert f.loc["2019-05-01", "neutral"] == 4.25 and f.loc["2019-06-01", "neutral"] == 4.0
    assert f.loc["2026-12-01", "neutral_low"] == 3.75 and f.loc["2026-12-01", "neutral_high"] == 4.75
    expected = f["neutral"] + 1.5 * (f["expected"] - 3) + 0.5 * f["gap"]
    assert (f["taylor_expected"] - expected).abs().max() < 1e-12
    balanced = f["neutral"] + 1.5 * (f["core"] - 3) + 1.0 * f["gap"]
    assert (f["balanced_core"] - balanced).abs().max() < 1e-12
    # The survey reaches December: core inflation carries November, the gap October.
    assert r.carried == {"core": pd.Timestamp("2026-11-01"), "gap": pd.Timestamp("2026-10-01")}
    assert f.loc["2026-12-01", "gap"] == f.loc["2026-10-01", "gap"]
    assert r.tpm_now == 4.75 and r.tpm_day == pd.Timestamp("2026-12-16")
    assert f.loc["2026-12-01", "tpm"] == 4.75 and f.loc["2026-11-01", "tpm"] == 4.5


def test_each_gap_uses_only_the_data_up_to_its_month(tmp_path):
    from chilelatido.site.policy_rules import hp_trend, one_sided_gap

    path = write_inputs(tmp_path)
    level = Data(tmp_path / "series")("imacec_nonmining_sa")
    gaps = one_sided_gap(level, pd.Timestamp("2016-09-01"))
    cut = level[level.index <= "2018-03-01"]
    y = 100 * np.log(cut.to_numpy())
    assert gaps[pd.Timestamp("2018-03-01")] == pytest.approx(y[-1] - hp_trend(y)[-1])
    # Later data do not move an earlier month's gap.
    assert one_sided_gap(cut, pd.Timestamp("2016-09-01"))[pd.Timestamp("2018-03-01")] == pytest.approx(
        gaps[pd.Timestamp("2018-03-01")])


def test_site_and_rebuild_agree(tmp_path):
    from chilelatido.site.policy_rules import rules_measures

    path = write_inputs(tmp_path)
    site = rules_measures(Data(tmp_path / "series"), path)
    spec = importlib.util.spec_from_file_location("rules_rebuild", ROOT / "measures" / "policy_rules" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rebuilt = module.build(tmp_path, path)
    assert set(site) == set(rebuilt) and "rules_taylor_expected" in site
    for key, value in site.items():
        assert rebuilt[key]["date"] == value["date"], key
        assert rebuilt[key]["value"] == pytest.approx(value["value"], abs=1e-6), key


def test_the_section_reads_in_both_languages(tmp_path):
    from chilelatido.site.policy_rules import rules_section

    path = write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    for lang in (ES, EN):
        section = rules_section(d, F(lang), path)
        assert section is not None and section.id == "reglas"
        text = " ".join([section.title, section.intro] + [p.reading + " " + p.footnote for p in section.panels]
                        + [" ".join(row) for grid in section.grids for row in grid.rows])
        assert ";" not in text and "Econvitals" not in text
        assert ("16 dic 2026" in text) if lang is ES else ("Dec 16, 2026" in text)


def test_the_registry_holds_the_banco_centrals_revisions():
    from chilelatido.site.policy_rules import read_neutral

    table = read_neutral()
    assert list(table["from"].dt.strftime("%Y-%m")) == ["2016-09", "2019-06", "2021-06", "2022-12", "2023-12", "2025-12"]
    assert ((table["low"] + table["high"]) / 2 - table["point"]).abs().max() < 1e-9
    assert table["document"].str.len().min() > 20 and table["url"].str.startswith("https://").all()
