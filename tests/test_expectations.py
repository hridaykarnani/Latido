"""Offline tests for the survey medians shown next to upcoming releases (chilelatido.site.home.survey_expectation).
Every number is synthetic."""

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.home import survey_expectation
from chilelatido.tidy import write_series


def write_surveys(root):
    write_series("eee_imacec", pd.Series([1.2, 0.4], index=pd.to_datetime(["2026-11-01", "2026-12-01"])), root)
    write_series("eee_imacec_nonmining", pd.Series([1.5, 0.8], index=pd.to_datetime(["2026-11-01", "2026-12-01"])), root)
    # Two EOF rounds in December: the later one is the expectation for December's CPI.
    write_series("eof_cpi", pd.Series([0.3, -0.1, 0.2], index=pd.to_datetime(["2026-11-11", "2026-12-10", "2026-12-28"])),
                 root)


def test_imacec_takes_the_economists_survey_of_the_following_month(tmp_path):
    write_surveys(tmp_path)
    d = Data(tmp_path)
    assert survey_expectation(d, "IMACEC - noviembre 2026", F(ES)) == "EEE de dic: +0,4% en 12 meses; no minero +0,8%"
    assert survey_expectation(d, "IMACEC - noviembre 2026", F(EN)) == "Dec EEE: +0.4% over 12 months; non-mining +0.8%"
    assert survey_expectation(d, "IMACEC - diciembre 2026", F(ES)) == ""  # January's survey is not out yet


def test_cpi_takes_the_last_traders_survey_of_the_same_month(tmp_path):
    write_surveys(tmp_path)
    d = Data(tmp_path)
    name = "Índice de Precios al Consumidor (IPC), período diciembre 2026"
    assert survey_expectation(d, name, F(ES)) == "EOF del 28 dic: +0,2% en el mes"
    assert survey_expectation(d, name, F(EN)) == "Dec 28 EOF: +0.2% in the month"


def test_other_releases_have_no_expectation(tmp_path):
    write_surveys(tmp_path)
    d = Data(tmp_path)
    assert survey_expectation(d, "Empleo Nacional, período septiembre – noviembre 2026", F(ES)) == ""
    assert survey_expectation(None, "IMACEC - noviembre 2026", F(ES)) == ""


def test_a_released_cpi_shows_what_the_traders_expected(tmp_path):
    from chilelatido.site.home import recent_expectation

    months = pd.date_range("2026-01-01", "2026-11-01", freq="MS")
    write_series("cpi_var", pd.Series(0.6, index=months), tmp_path)
    write_series("eof_cpi", pd.Series([0.3, 0.4], index=pd.to_datetime(["2026-10-09", "2026-11-11"])), tmp_path)
    d = Data(tmp_path)
    assert recent_expectation(d, F(ES), "IPC, variación mensual") == "esperado +0,4% (EOF)"
    assert recent_expectation(d, F(EN), "CPI, monthly change") == "expected +0.4% (EOF)"
    assert recent_expectation(d, F(ES), "IPC, variación en 12 meses") == ""
    # Without a survey for the latest month, nothing is shown.
    write_series("eof_cpi", pd.Series([0.3], index=pd.to_datetime(["2026-10-09"])), tmp_path)
    assert recent_expectation(Data(tmp_path), F(ES), "IPC, variación mensual") == ""
