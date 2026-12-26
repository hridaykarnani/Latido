"""Offline tests for the financial conditions index (Mercados, Condiciones financieras). Every series below is
synthetic, made up for the tests: random walks and cycles with the shapes and frequencies of the real inputs."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]
LAST_DAY = pd.Timestamp("2026-12-15")  # a Tuesday: December is the month to date


def _csv(path: Path, frame: pd.DataFrame):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def write_inputs(root: Path, seed: int = 7, last_day: pd.Timestamp = LAST_DAY, embig_shift: float = 0.0,
                 mortgage_end: str | None = None, bls_end: str | None = None, imf: bool = False):
    """Every input of the index, synthetic. ``embig_shift`` adds bp to the EMBIG's last month (a test of its sign);
    ``mortgage_end`` and ``bls_end`` cut those inputs early (tests of the ragged edge); ``imf`` writes an IMF index
    for Chile (made up, in the layout of data/imf/fci_chile.csv) for the comparison view."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("1995-01-02", last_day)
    months = pd.date_range("1990-01-01", last_day, freq="MS")
    n, m = len(days), len(months)
    cycle = np.sin(np.arange(n) / 260.0)
    series = root / "series"

    def walk(scale, size):
        return np.cumsum(rng.normal(0, scale, size))

    tpm = pd.Series(np.clip(5 + 2 * cycle + walk(0.01, n), 0.5, None), index=days)
    write_series("tpm", tpm[days >= "1997-02-07"].round(2), series)
    write_series("bcu_10y", pd.Series(2.5 + 0.5 * cycle + walk(0.005, n), index=days)[days >= "2002-09-02"].round(3), series)
    write_series("prc_8y", pd.Series(3.4 + walk(0.05, m), index=months)[(months >= "1992-04-01") & (months <= "2002-08-01")],
                 series)
    survey = months[months >= "2001-09-01"]
    write_series("eee_tpm_23m", pd.Series(5 + walk(0.05, len(survey)), index=survey + pd.Timedelta(days=9)), series)
    write_series("eee_infl_11m", pd.Series(3 + walk(0.03, len(survey)), index=survey + pd.Timedelta(days=9)), series)
    quarters = pd.date_range("2003-01-01", bls_end or "2026-07-01", freq="QS")
    common = 20 * np.sin(np.arange(len(quarters)) / 3.0)
    for g in ("consumer", "mortgage", "large", "sme"):
        write_series(f"bls_standards_{g}", pd.Series(common + rng.normal(0, 8, len(quarters)), index=quarters).round(2),
                     series)
    housing = months[(months >= "2002-01-01") & (months <= (mortgage_end or "2026-11-01"))]
    write_series("rate_housing_rm", pd.Series(4.5 + walk(0.05, len(housing)), index=housing).round(2), series)
    ipsa_months = months[months <= "2026-10-01"]
    ipsa = pd.Series(1000 * np.exp(walk(0.05, len(ipsa_months))), index=ipsa_months)
    write_series("ipsa", ipsa.round(2), series)
    write_series("cpi_var_hist", pd.Series(0.3 + rng.normal(0, 0.2, m - 1), index=months[:-1]).round(2), series)
    usd = pd.Series(500 * np.exp(walk(0.006, n)), index=days)
    write_series("usd_observed", usd.round(2), series)
    write_series("tcm", pd.Series(100 * np.exp(walk(0.004, n)), index=days).round(3), series)
    embig = pd.Series(np.exp(4.9 + 0.3 * cycle + walk(0.01, n)), index=days)[days >= "1999-05-03"]
    embig[embig.index >= pd.Timestamp(last_day.year, last_day.month, 1)] += embig_shift
    _csv(root / "bcrp" / "embig.csv", pd.DataFrame({"date": embig.index.strftime("%Y-%m-%d"), "chile": embig.round(1)}))
    fund_days = pd.date_range("2020-01-01", last_day, freq="D")
    fund = pd.Series(3000 * np.exp(walk(0.01, len(fund_days))), index=fund_days)
    _csv(root / "cmf" / "ipsa_fund.csv", pd.DataFrame({"date": fund_days.strftime("%Y-%m-%d"), "value": fund.round(2)}))
    ebp_months = pd.date_range("1973-01-01", last_day - pd.DateOffset(months=1), freq="MS")
    _csv(root / "global" / "ebp.csv", pd.DataFrame({"date": ebp_months.strftime("%Y-%m-%d"), "gz_spread": 2.0,
                                                    "ebp": walk(0.1, len(ebp_months)).round(4)}))
    ofr_days = days[days >= "2000-01-03"]
    _csv(root / "global" / "ofr_fsi.csv", pd.DataFrame({"date": ofr_days.strftime("%Y-%m-%d"),
                                                        "fsi": (2 * np.sin(np.arange(len(ofr_days)) / 300.0)
                                                                + rng.normal(0, 0.3, len(ofr_days))).round(3)}))
    broad = days[days >= "2006-01-02"]
    _csv(root / "fred" / "dtwexbgs.csv", pd.DataFrame({"date": broad.strftime("%Y-%m-%d"),
                                                       "value": (100 * np.exp(walk(0.003, len(broad)))).round(4)}))
    goods = days[days <= "2019-12-31"]
    _csv(root / "fred" / "dtwexb.csv", pd.DataFrame({"date": goods.strftime("%Y-%m-%d"),
                                                     "value": (90 * np.exp(walk(0.003, len(goods)))).round(4)}))
    # The 5-year peso bond and the 5-year Treasury (FRED, a day behind), for the local-currency sovereign spread.
    five = days[days >= "2002-09-12"]
    write_series("bcp_5y", pd.Series(5 + 0.8 * np.sin(np.arange(len(five)) / 260.0) + walk(0.006, len(five)),
                                     index=five).round(2), series)
    treasury = days[days < last_day]
    _csv(root / "fred" / "dgs5.csv", pd.DataFrame({"date": treasury.strftime("%Y-%m-%d"),
                                                   "value": (3 + walk(0.004, len(treasury))).round(2)}))
    if imf:
        imf_months = pd.date_range("1999-01-01", "2016-06-01", freq="MS")
        values = np.sin(np.arange(len(imf_months)) / 20.0) + rng.normal(0, 0.3, len(imf_months))
        _csv(root / "imf" / "fci_chile.csv", pd.DataFrame({"date": imf_months.strftime("%Y-%m-%d"), "fci": values.round(4)}))
        (root / "imf" / "fci_source.json").write_text(
            '{"source": "Global Financial Stability Report, April 2017, Figure 3.2"}\n')


def truncate(source: Path, target: Path, day: pd.Timestamp):
    """A copy of every input with nothing after ``day`` (the same draws, fewer days)."""
    for path in source.rglob("*.csv"):
        frame = pd.read_csv(path)
        if "date" in frame:
            frame = frame[pd.to_datetime(frame["date"]) <= day]
        out = target / path.relative_to(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(out, index=False)


def load_rebuild():
    spec = importlib.util.spec_from_file_location("fci_rebuild", ROOT / "measures" / "financial_conditions" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def data(tmp_path):
    write_inputs(tmp_path)
    return tmp_path


def test_contributions_add_up_and_the_scale_is_one(data):
    from chilelatido.site.fci import conditions

    c = conditions(Data(data / "series"))
    assert c is not None and c.partial and c.latest == pd.Timestamp("2026-12-01") and c.day == LAST_DAY
    assert (c.contributions.sum(axis=1) - c.index).abs().max() < 1e-12
    assert (c.channels.sum(axis=1) - c.index).abs().max() < 1e-12
    assert c.full_months().std() == pytest.approx(1.0)
    # Three channels are enough: before the mortgage spread (September 2002, when the BCU starts) the index runs
    # without credit.
    assert c.index.index[0] == pd.Timestamp("1997-02-01")
    assert c.channels.loc[: "2002-08-01", "credit"].isna().all()
    assert c.first_full == pd.Timestamp("2002-09-01")


def test_a_wider_sovereign_spread_tightens_conditions(tmp_path):
    from chilelatido.site.fci import conditions

    write_inputs(tmp_path / "a")
    write_inputs(tmp_path / "b", embig_shift=150.0)
    calm, wide = conditions(Data(tmp_path / "a" / "series")), conditions(Data(tmp_path / "b" / "series"))
    month = wide.latest
    assert wide.contributions.loc[month, "embig"] > calm.contributions.loc[month, "embig"]
    assert wide.value(month) > calm.value(month)


def test_unpublished_indicators_carry_only_so_far(tmp_path):
    from chilelatido.site.fci import conditions

    # The mortgage rate stops in July: carried August to October (three months), not in November or December. The
    # survey stops in the first quarter (January to March): carried April to August (five months).
    write_inputs(tmp_path, mortgage_end="2026-07-01", bls_end="2026-01-01")
    c = conditions(Data(tmp_path / "series"))
    carried = c.carried
    assert carried.loc["2026-08-01":"2026-10-01", "mortgage_spread"].all()
    assert c.z.loc["2026-11-01":, "mortgage_spread"].isna().all()
    assert carried.loc["2026-04-01":"2026-08-01", "lending_standards"].all()
    assert c.z.loc["2026-09-01":, "lending_standards"].isna().all()
    assert c.z.loc["2026-10-01", "mortgage_spread"] == c.z.loc["2026-07-01", "mortgage_spread"]
    # With neither credit indicator in December, credit drops out and three channels remain.
    assert np.isnan(c.channels.loc["2026-12-01", "credit"]) and c.observed.loc["2026-12-01"] == 3


def test_the_month_to_date_moves_nothing_before_it(tmp_path):
    from chilelatido.site.fci import conditions

    # The same data with and without December's first days: the full months do not change, because averages, standard
    # deviations and scales leave the month to date out.
    write_inputs(tmp_path / "with")
    truncate(tmp_path / "with", tmp_path / "without", pd.Timestamp("2026-11-30"))
    a, b = conditions(Data(tmp_path / "with" / "series")), conditions(Data(tmp_path / "without" / "series"))
    assert a.partial and not b.partial and b.latest == pd.Timestamp("2026-11-01")
    common = b.index.index
    assert (a.index.reindex(common) - b.index).abs().max() < 1e-12


def test_a_month_with_too_few_days_waits(tmp_path):
    from chilelatido.site.fci import conditions

    write_inputs(tmp_path / "all")
    truncate(tmp_path / "all", tmp_path / "early", pd.Timestamp("2026-12-03"))  # three market days of December
    c = conditions(Data(tmp_path / "early" / "series"))
    assert c.latest == pd.Timestamp("2026-11-01") and not c.partial


def test_site_and_rebuild_agree(data):
    from chilelatido.site.fci import fci_measures

    site = fci_measures(Data(data / "series"))
    rebuilt = load_rebuild().build(data)
    assert set(site) == set(rebuilt) and "fci_latest" in site
    for key, value in site.items():
        assert rebuilt[key]["date"] == value["date"], key
        assert rebuilt[key]["value"] == pytest.approx(value["value"], abs=1e-9), key


def test_the_section_reads_in_both_languages(data):
    from chilelatido.site.fci import fci_section

    d = Data(data / "series")
    for lang in (ES, EN):
        f = F(lang)
        section = fci_section(d, f)
        assert section is not None and section.id == "condiciones"
        text = " ".join([section.title, section.intro] + [p.reading + " " + p.footnote for p in section.panels]
                        + [row.label + " " + row.period for bar in section.bars for row in bar.rows])
        assert ";" not in text and "Econvitals" not in text
        assert len(section.bars[0].rows) == 12
        if lang is ES:
            assert "hasta el 15" in text and "más estrechas" in text
        else:
            assert "to the 15th" in text and "tighter" in text


def test_the_imf_index_is_a_second_view(tmp_path):
    from chilelatido.site.charts import Switch
    from chilelatido.site.fci import conditions, fci_section, imf_comparison

    write_inputs(tmp_path, imf=True)
    d = Data(tmp_path / "series")
    imf, corr, corr12 = imf_comparison(d, conditions(d))
    assert imf.index[0] == pd.Timestamp("1999-01-01") and imf.index[-1] == pd.Timestamp("2016-06-01")
    assert -1 <= corr <= 1 and -1 <= corr12 <= 1
    for lang, words in ((ES, ("Frente al FMI", "abril de 2017")), (EN, ("Against the IMF", "April 2017"))):
        section = fci_section(d, F(lang))
        figure = section.panels[0].charts[0]
        assert isinstance(figure, Switch) and len(figure.views) == 2
        assert all(w in " ".join(figure.labels) + section.panels[0].footnote for w in words)
        assert ";" not in section.panels[0].footnote
    # The correlations are house-measure values, and the independent rebuild finds the same.
    from chilelatido.site.fci import fci_measures

    site = fci_measures(d)
    rebuilt = load_rebuild().build(tmp_path)
    assert site["fci_imf_corr"]["date"] == "2016-06-01" and site["fci_imf_corr"]["value"] == pytest.approx(corr)
    for key in ("fci_imf_corr", "fci_imf_corr_12m"):
        assert rebuilt[key]["value"] == pytest.approx(site[key]["value"], abs=1e-9)
    # Without the IMF's file, the panel keeps its single chart.
    write_inputs(tmp_path / "plain")
    plain = fci_section(Data(tmp_path / "plain" / "series"), F(ES))
    assert not isinstance(plain.panels[0].charts[0], Switch)


def test_peaks_are_one_per_episode():
    from chilelatido.site.fci import peaks

    months = pd.date_range("2000-01-01", periods=120, freq="MS")
    s = pd.Series(0.0, index=months)
    s["2001-03-01"], s["2001-05-01"], s["2008-11-01"], s["2008-12-01"] = 2.0, 1.9, 3.0, 3.5
    picked = peaks(s, 2)
    assert [w for w, _ in picked] == [pd.Timestamp("2008-12-01"), pd.Timestamp("2001-03-01")]
