"""Offline tests for the Encuestas section (chilelatido.site.surveys) and the economists' dots in the policy chart.
Every number is synthetic."""

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.home import policy_chart
from chilelatido.site.surveys import gdp_questions, survey_rows, surveys_section
from chilelatido.tidy import write_series

MONTHS = pd.to_datetime(["2026-11-01", "2026-12-01"])
ROUNDS = pd.to_datetime(["2026-12-10", "2026-12-22"])


def write_surveys(root):
    monthly = {"eee_tpm_next": (4.75, 4.75), "eee_tpm_11m": (4.5, 4.25), "eee_tpm_23m": (4.0, 4.0), "eee_tpm_lr": (4.0, 4.0),
               "eee_fx_11m": (980.0, 1000.0), "eee_fx_23m": (960.0, 970.0), "eee_gdp_lr": (2.3, 2.2),
               "eee_infl_11m": (3.4, 3.3), "eee_infl_23m": (3.0, 3.0), "eee_gdp_2026": (-0.3, -0.4),
               "eee_gdp_2027": (2.8, 2.9), "eee_gdp_2028": (2.7, 2.7)}
    for key, values in monthly.items():
        write_series(key, pd.Series(values, index=MONTHS), root)
    write_series("eee_gdp_2025", pd.Series([2.4], index=pd.to_datetime(["2026-01-01"])), root)  # no longer asked
    for key, values in {"eof_tpm": (4.75, 4.75), "eof_tpm_12m": (4.5, 4.5), "eof_tpm_24m": (4.25, 4.0),
                        "eof_infl_12m": (3.2, 3.1), "eof_infl_13_24m": (3.0, 3.0), "eof_fx_28d": (1005.0, 1012.0)}.items():
        write_series(key, pd.Series(values, index=ROUNDS), root)
    write_series("tpm", pd.Series([4.5, 4.75], index=pd.to_datetime(["2026-10-28", "2026-12-16"])), root)
    write_series("usd_observed", pd.Series([1010.87], index=pd.to_datetime(["2026-12-23"])), root)
    write_series("cpi_yoy", pd.Series([4.8], index=pd.to_datetime(["2026-11-01"])), root)


def test_gdp_rows_follow_the_years_the_latest_survey_asks_about(tmp_path):
    write_surveys(tmp_path)
    keys = [q.key for q in gdp_questions(Data(tmp_path))]
    assert keys == ["eee_gdp_2026", "eee_gdp_2027", "eee_gdp_2028", "eee_gdp_lr"]


def test_rows_give_the_latest_round_the_one_before_and_today(tmp_path):
    write_surveys(tmp_path)
    rows = {r[0]: r for r in survey_rows(Data(tmp_path), F(ES))}
    assert rows["TPM a 11 meses"][1:] == ["4,25%", "EEE, dic 2026", "4,50%", "4,75%"]
    assert rows["Dólar a 28 días"][1:] == ["1.012", "EOF, 22 dic 2026", "1.005", "1.011"]
    assert rows["PIB 2027"][4] == ""  # no figure for today


def test_section_reads_the_economists_median_in_both_languages(tmp_path):
    write_surveys(tmp_path)
    es = surveys_section(Data(tmp_path), F(ES))
    en = surveys_section(Data(tmp_path), F(EN))
    assert es.id == "encuestas"
    assert es.intro == ("En la encuesta de dic 2026, la mediana de los economistas espera la TPM en 4,25% dentro de 11 meses "
                        "y en 4,00% dentro de 23, una inflación de 3,0% a dos años, el dólar en 1.000 pesos dentro de 11 "
                        "meses y un crecimiento del PIB de 2,9% en 2027.")
    assert en.intro.startswith("In the Dec 2026 survey, the economists' median expects the policy rate at 4.25% in 11 months")


def test_policy_chart_adds_the_economists_dots(tmp_path):
    write_surveys(tmp_path)
    chart, _ = policy_chart(Data(tmp_path), F(ES))
    eee = [s for s in chart.spec["series"] if s["slot"] == 4]
    assert eee and eee[0]["kind"] == "dots"
    assert eee[0]["points"] == [["2027-11-01", 4.25], ["2028-11-01", 4.0]]
    assert ["Mediana EEE, 11 meses", "4,25%"] in chart.table_rows or any("Mediana EEE, 11 meses" in r[0] for r in chart.table_rows)


def test_no_section_without_surveys(tmp_path):
    write_series("tpm", pd.Series([4.75], index=pd.to_datetime(["2026-12-16"])), tmp_path)
    assert surveys_section(Data(tmp_path), F(ES)) is None


def test_next_meeting_rows_name_the_meeting_the_survey_asked_about(tmp_path):
    root = tmp_path / "series"
    write_surveys(root)
    (tmp_path / "bcch").mkdir()
    (tmp_path / "bcch" / "rpm.csv").write_text("date,action,level\n2026-12-15,hike,4.75\n")  # synthetic
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("date,time,source,category,release,url\n"  # synthetic
                        "2027-01-26,18:00,BCCh,Política Monetaria,Reunión de Política Monetaria (RPM) - enero 2027,\n")
    rows = survey_rows(Data(root, calendar), F(ES))
    labels = [r[0] for r in rows if r[0].startswith("TPM en la reunión")]
    # The EEE of December came out before the December meeting, the EOF of December 22 after it.
    assert labels == ["TPM en la reunión del 15 dic 2026", "TPM en la reunión del 26 ene 2027"]
    en = [r[0] for r in survey_rows(Data(root, calendar), F(EN)) if r[0].startswith("Policy rate at")]
    assert en == ["Policy rate at the Dec 15, 2026 meeting", "Policy rate at the Jan 26, 2027 meeting"]
