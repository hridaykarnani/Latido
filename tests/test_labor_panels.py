"""Offline tests for the ENE sections on the Empleo page. The ENE tables here are synthetic."""

import re
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from chilelatido import site
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.labor_panels import changed_by, informality_row, underutilization_section

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def write_tables(data_dir):
    months = pd.date_range("2025-06-01", "2026-10-01", freq="MS")
    n = len(months)
    ft = np.linspace(9800, 10000, n)
    do = np.linspace(880, 860, n)
    ids, tpi, ftp = np.full(n, 30.0), np.linspace(700, 720, n), np.linspace(900, 950, n)
    fta = ft + ids + ftp
    under = pd.DataFrame({
        "month": months.strftime("%Y-%m-%d"), "labor_force": ft, "employed": ft - do, "unemployed": do,
        "available_starters": ids, "involuntary_part_time": tpi, "employed_searching": 100.0,
        "potential_labor_force": ftp, "extended_labor_force": fta, "unemployment_rate": do / ft * 100,
        "labor_pressure_rate": 15.0, "su1": (do + ids) / (ft + ids) * 100, "su2": (do + ids + tpi) / (ft + ids) * 100,
        "su3": (do + ids + ftp) / fta * 100, "su4": (do + ids + tpi + ftp) / fta * 100})
    formal, informal = np.linspace(6400, 6450, n), np.linspace(2500, 2480, n)
    inf = pd.DataFrame({
        "month": months.strftime("%Y-%m-%d"), "formal": formal, "informal": informal, "formal_men": formal * 0.55,
        "informal_men": informal * 0.5, "formal_women": formal * 0.45, "informal_women": informal * 0.5,
        "informality_rate": informal / (formal + informal) * 100, "informality_rate_men": 25.0, "informality_rate_women": 30.0})
    (data_dir / "ine").mkdir(parents=True, exist_ok=True)
    under.to_csv(data_dir / "ine" / "ene_underutilization.csv", index=False)
    inf.to_csv(data_dir / "ine" / "ene_informality.csv", index=False)
    return under, inf


def test_sections_and_rows(tmp_path):
    under, inf = write_tables(tmp_path)
    d = Data(tmp_path / "series")
    f = F(ES)
    section = underutilization_section(d, f)
    assert section is not None and section.id == "subutilizacion"
    text = section.panels[0].reading
    assert "ago–oct 2026" in text and f"{under['su4'].iloc[-1]:.1f}".replace(".", ",") + "%" in text
    row = informality_row(d, F(EN))
    assert row.value == f"{inf['informality_rate'].iloc[-1]:.1f}%" and row.period == "Aug–Oct 2026"
    assert changed_by(F(EN), 12.4) == ("aumentó en 12 mil personas", "rose by 12 thousand")
    assert changed_by(F(ES), -0.2)[0] == "no cambió"


def test_empleo_page_shows_the_new_sections_in_both_languages(tmp_path):
    write_tables(tmp_path)
    site.build(tmp_path / "series", tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    page = (tmp_path / "out" / "empleo" / "index.html").read_text()
    for text in ("Subutilización", "Underutilization", "Informalidad", "Informality", "Tasa de ocupación informal",
                 "Informal employment rate", 'id="subutilizacion"', 'id="en-informalidad"'):
        assert text in page, text
    home = (tmp_path / "out" / "index.html").read_text()
    shown = re.sub(r'<script type="application/json" id="search-index">.*?</script>', "", home, flags=re.S)
    assert "Tasa de ocupación informal" in shown and "Subutilización total (SU4)" not in shown  # the index names it


def test_productivity_and_sector_jobs(tmp_path):
    from chilelatido.ine import SECTORS
    from chilelatido.site.productivity import productivity, productivity_section, sectors_jobs_section
    from chilelatido.tidy import write_series

    months = pd.date_range("2024-01-01", "2026-10-01", freq="MS")
    n = len(months)
    hours = pd.DataFrame({"month": months.strftime("%Y-%m-%d"), "employed": np.linspace(9000, 9300, n),
                          "employed_reporting_hours": np.linspace(8990, 9290, n), "hours_effective": 37.0,
                          "hours_effective_present": 39.0, "hours_usual": 41.0})  # synthetic
    (tmp_path / "ine").mkdir(parents=True, exist_ok=True)
    hours.to_csv(tmp_path / "ine" / "ene_hours.csv", index=False)
    quarters = pd.date_range("2024-01-01", "2026-07-01", freq="QS")
    write_series("gdp_q", pd.Series(np.linspace(50000, 52000, len(quarters)), index=quarters), tmp_path / "series")
    # Employment by sector in INE's bulletin classification (BDE): 140 thousand in each sector, health adding one
    # thousand a month and commerce losing one.
    k = np.arange(1, n + 1)
    for _, key, _, _ in SECTORS:
        if key in ("total", "unknown", "extraterritorial"):
            continue
        grow = 1 if key == "health" else (-1 if key == "commerce" else 0)
        write_series(f"employed_sector_{key}", pd.Series(140.0 + grow * k, index=months), tmp_path / "series")
    d = Data(tmp_path / "series")
    frame = productivity(d)
    assert frame.index[-1] == pd.Timestamp("2026-07-01")
    section = productivity_section(d, F(ES))
    assert section is not None and "PIB por hora trabajada" in section.panels[0].reading
    jobs = sectors_jobs_section(d, F(EN))
    reading = jobs.panels[0].reading
    # October 2026 against October 2025: 174 against 162 thousand in health, 106 against 118 in commerce.
    assert "health and social work (+12 thousand, +7.4%)" in reading and "retail and wholesale trade (−12 thousand, −10.2%)" in reading
    # Twenty sectors in the table. Breadth and dispersion need two years of 12-month changes, which these data lack.
    assert len(jobs.bars[0].rows) == 20 and [p.title for p in jobs.panels] == ["Employment by sector"]


def test_rise_from_low_uses_the_previous_twelve_months(tmp_path):
    from chilelatido.site.labor_panels import rise_from_low, unemployment_rise_panel
    from chilelatido.tidy import write_series

    months = pd.date_range("2018-01-01", "2026-10-01", freq="MS")
    rate = pd.Series(8.0, index=months)  # synthetic: flat at 8%, a bump in 2020, then up to 9.5% in 2026
    rate[(months >= "2020-04-01") & (months <= "2020-12-01")] = 10.0
    rate[months >= "2026-07-01"] = [8.5, 9.0, 9.2, 9.5]
    rise = rise_from_low(rate)
    assert rise.index[0] == pd.Timestamp("2019-01-01") and rise[pd.Timestamp("2026-10-01")] == 1.5
    assert rise[pd.Timestamp("2021-01-01")] == 0.0  # December 2020's 10% is not the low; 8% in Jan 2020 is
    root = tmp_path / "series"
    write_series("unemployment", rate, root)
    panel = unemployment_rise_panel(Data(root), F(ES))
    assert "de ago–oct 2026 (9,5%) está 1,5 puntos sobre su mínimo de los 12 meses anteriores (8,0%" in panel.reading
    assert "Es el alza más grande desde ene–mar 2020" not in panel.reading
    assert "Es el alza más grande desde " in panel.reading and "por sobre ese umbral" in panel.reading
    assert "en algún momento de 1 de los 6 años entre 2020 y 2025" in panel.reading


def test_groups_section_splits_employment_and_unemployment(tmp_path):
    from chilelatido.site.labor_panels import CATEGORIES, groups_section
    from chilelatido.tidy import write_series

    root = tmp_path / "series"
    months = pd.date_range("2025-01-01", "2026-10-01", freq="MS")
    synthetic = {"employed_wage_earners": (6000.0, 85.0), "employed_own_account": (2000.0, -20.0), "employed_employers": (300.0, 0.0),
                 "employed_domestic": (250.0, 0.0), "employed_family": (50.0, 0.0)}  # synthetic levels, change over 12 months
    for key, (level, change) in synthetic.items():
        write_series(key, pd.Series([level] * (len(months) - 12) + [level + change] * 12, index=months), root)
    write_series("unemployment_women", pd.Series([9.0] * (len(months) - 12) + [10.4] * 12, index=months), root)
    write_series("unemployment_men", pd.Series([8.0] * (len(months) - 12) + [8.5] * 12, index=months), root)
    section = groups_section(Data(root), F(ES))
    sex, category = section.panels
    assert sex.reading == ("En ago–oct 2026, la tasa de desocupación desestacionalizada fue 10,4% para las mujeres (+1,4 pp en "
                           "un año) y 8,5% para los hombres (+0,5 pp).")
    assert category.reading == ("En ago–oct 2026, frente a un año antes, el número de asalariados aumentó en 85 mil personas y "
                                "el de trabajadores por cuenta propia disminuyó en 20 mil personas. Sumando empleadores, servicio "
                                "doméstico y familiares no remunerados, la ocupación aumentó en 65 mil personas.")
    assert len(CATEGORIES) == 5
    # The chart stacks the five categories' changes, and its line is their sum.
    spec = category.charts[0].spec
    assert [s["kind"] for s in spec["series"]] == ["stack"] * 5 + ["total"]
    assert [s["slot"] for s in spec["series"]] == [1, 2, 3, 4, 0, 0]
    assert spec["series"][-1]["v"][-1] == 65  # 85 − 20 + 0 + 0 + 0, in thousands


def test_prime_age_rate_uses_the_three_middle_groups(tmp_path):
    from chilelatido.site.labor_panels import prime_age_panel, prime_age_rate

    ine = tmp_path / "ine"
    ine.mkdir()
    months = pd.date_range("2019-01-01", "2026-10-01", freq="MS")
    rows = []
    for month in months:  # synthetic: 80% employed in 2019, 75% in the last year
        rate = 0.80 if month.year == 2019 else (0.75 if month > pd.Timestamp("2025-10-01") else 0.78)
        for age in ["15-24", "25-34", "35-44", "45-54", "55-64", "65-Más"]:
            share = rate if age in ("25-34", "35-44", "45-54") else 0.4
            rows.append({"month": month.strftime("%Y-%m-%d"), "age": age, "population": 1000.0,
                         "labor_force": 1000.0 * share + 50, "employed": 1000.0 * share})
    pd.DataFrame(rows).to_csv(ine / "ene_ages.csv", index=False)
    (tmp_path / "series").mkdir()
    d = Data(tmp_path / "series")
    rate = prime_age_rate(d)
    assert rate.iloc[-1] == 75.0 and rate[pd.Timestamp("2019-06-01")] == 80.0
    panel = prime_age_panel(d, F(ES))
    assert panel.reading.startswith("En ago–oct 2026, 75,0% de las personas de 25 a 54 años tenía empleo (−3,0 pp en un año, "
                                    "−5,0 pp frente al mismo trimestre de 2019).")


def test_unemployment_by_age_reads_the_young_and_prime_age(tmp_path):
    from chilelatido.site.labor_panels import unemployment_by_age

    ine = tmp_path / "ine"
    ine.mkdir()
    months = pd.date_range("2024-01-01", "2026-10-01", freq="MS")
    rows = []
    for month in months:  # synthetic: youth unemployment 20% then 25% in the last year; 8% for everyone else
        young = 0.25 if month > pd.Timestamp("2025-10-01") else 0.20
        for age in ["15-24", "25-34", "35-44", "45-54", "55-64", "65-Más"]:
            rate = young if age == "15-24" else 0.08
            rows.append({"month": month.strftime("%Y-%m-%d"), "age": age, "population": 2000.0,
                         "labor_force": 1000.0, "employed": 1000.0 * (1 - rate)})
    pd.DataFrame(rows).to_csv(ine / "ene_ages.csv", index=False)
    (tmp_path / "series").mkdir()
    panel, table = unemployment_by_age(Data(tmp_path / "series"), F(ES))
    assert panel.reading == ("En ago–oct 2026, la tasa de desocupación de los jóvenes de 15 a 24 años fue 25,0% (+5,0 pp en un "
                             "año), frente a 8,0% entre las personas de 25 a 54 años.")
    assert table.rows[0].label == "15 a 24 años" and table.rows[0].highlight and len(table.rows) == 6
