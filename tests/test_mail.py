"""Offline tests for the weekly email (chilelatido.mail). Every series and calendar row in the synthetic setups is made
up for the tests. The last tests build the weekly from the committed data, when the repository has them."""

from pathlib import Path

import pandas as pd
import pytest

from chilelatido.mail import archive, guard
from chilelatido.mail.render import render, visible_text
from chilelatido.mail.weekly import (
    GREEN,
    MANAGE,
    RED,
    UNSUBSCRIBE_ALL,
    UNSUBSCRIBE_LIST,
    Market,
    _move,
    build_weekly,
    chart_url,
    latest_issue,
    market_groups,
    spec_for,
    week_bounds,
)
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_meta, write_series

ROOT = Path(__file__).resolve().parents[1]


def monthly(start, values):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def setup(tmp_path, calendar_rows, extra=None):
    """A synthetic week: producer prices out on Thursday, December 24, 2026, a policy rate, a dollar and a 2-year swap."""
    root = tmp_path / "series"
    keys = {}

    def put(key, series, freq):
        write_series(key, series, root)
        keys[key] = freq

    days = pd.bdate_range("2025-12-01", "2026-12-28")
    put("usd_observed", pd.Series(range(900, 900 + len(days)), index=days, dtype=float), "DAILY")
    put("tpm", pd.Series([4.5] * (len(days) - 9) + [4.75] * 9, index=days), "DAILY")
    put("spc_2y", pd.Series([5.0] * (len(days) - 5) + [5.2] * 5, index=days), "DAILY")
    put("ppi_total", monthly("2024-01-01", [100.0 + i for i in range(34)] + [120.0]), "MONTHLY")
    for key, (series, freq) in (extra or {}).items():
        put(key, series, freq)
    meta = pd.DataFrame({"key": list(keys), "frequency": list(keys.values())}).assign(
        **{c: "" for c in ["code", "title_es", "title_en", "first_date", "last_date", "n_obs", "raw_sha256"]})
    meta["changed_at"] = "2026-12-24T15:00:00+00:00"
    write_meta(meta.set_index("key"), root)
    cal = tmp_path / "calendar.csv"
    pd.DataFrame([{"time": "", "category": "", "url": "", **row} for row in calendar_rows],
                 columns=["date", "time", "source", "category", "release", "url"]).to_csv(cal, index=False)
    return Data(root, cal, today=pd.Timestamp("2026-12-26"))


CALENDAR = [
    {"date": "2026-12-24", "time": "09:00", "source": "INE",
     "release": "Índices de Precios de Productor (IPP), período noviembre 2026"},
    {"date": "2026-12-30", "time": "09:00", "source": "INE",
     "release": "Empleo Nacional, período septiembre – noviembre 2026"},
    {"date": "2026-12-23", "time": "08:30", "source": "BCCh",
     "release": "Indicadores de Coyuntura Semanal (ICS)"},  # does not update the site: left out
]


def test_the_week_runs_from_saturday_to_friday():
    b = week_bounds("2026-12-26")
    assert b["start"] == pd.Timestamp("2026-12-19") and b["end"] == pd.Timestamp("2026-12-25")
    assert b["market_end"] == pd.Timestamp("2026-12-25") and b["week_ref"] == pd.Timestamp("2026-12-18")
    assert b["year_ref"] == pd.Timestamp("2025-12-31")
    assert (b["next_start"], b["next_end"]) == (pd.Timestamp("2026-12-28"), pd.Timestamp("2027-01-01"))
    assert latest_issue("2026-12-29") == pd.Timestamp("2026-12-26") and latest_issue("2026-12-26") == pd.Timestamp("2026-12-26")


def test_releases_match_the_calendar_by_name():
    assert spec_for("Índices de Precios de Productor (IPP), período noviembre 2026").key == "ppi_total"
    assert spec_for("IMACEC - noviembre 2026").key == "imacec"
    assert spec_for("Comercio exterior semanal").key == "exports_weekly"
    assert spec_for("Comercio exterior - noviembre 2026").key == "exports_total"
    assert spec_for("Indicadores de Coyuntura Semanal (ICS)") is None


def test_links_open_the_chart_in_the_emails_language():
    assert chart_url(F(ES), "inflacion", "chart-ppi") == "https://hridaykarnani.github.io/Latido/inflacion/#es-chart-ppi"
    assert chart_url(F(EN), "inflacion", "chart-ppi") == \
        "https://hridaykarnani.github.io/Latido/inflacion/?lang=en#en-chart-ppi"


def test_colors_follow_the_price_and_turn_around_for_rates():
    price = Market("x", ("x", "x"), lambda d: None, "pct", 2, "", "")
    rate = Market("y", ("y", "y"), lambda d: None, "bp", 2, "", "", suffix="%", inverted=True)
    f = F(ES)
    assert _move(f, price, 101.0, 100.0).text == "+1,0%" and _move(f, price, 101.0, 100.0).tone == GREEN
    assert _move(f, price, 99.0, 100.0).tone == RED
    assert _move(f, rate, 5.2, 5.0).text == "+20 pb" and _move(f, rate, 5.2, 5.0).tone == RED
    assert _move(f, rate, 4.9, 5.0).tone == GREEN and _move(f, rate, 5.0, 5.0).tone == ""
    assert _move(F(EN), rate, 5.2, 5.0).text == "+20 bp"


def test_the_weekly_holds_the_weeks_release_with_the_figure_before(tmp_path):
    d = setup(tmp_path, CALENDAR)
    w = build_weekly(d, "es", "2026-12-26")
    assert [r.title for r in w.releases] == ["Precios de productor (IPP de industrias), noviembre"]
    ppi = w.releases[0]
    assert ppi.meta == "INE, jueves 24 dic, 9:00"
    # November: 120 against 122 a year earlier (−1,6%), after October's 133 against 121 (+9,9%).
    assert ppi.value[0] == "−1,6% a/a" and ppi.before[0] == "+9,9% a/a"
    assert ppi.survey == "Sin encuesta" and not ppi.has_survey
    assert ppi.url.endswith("inflacion/#es-chart-ppi")
    assert w.subject == "Datos de la semana: precios de productor"
    assert [c.title for c in w.coming] == ["Empleo Nacional, período septiembre – noviembre 2026"]
    assert w.coming[0].day == "miércoles 30 dic" and w.coming[0].time == "9:00"


def test_market_rows_compare_with_the_week_before_and_the_end_of_last_year(tmp_path):
    d = setup(tmp_path, CALENDAR)
    f = F(ES)
    b = week_bounds("2026-12-26")
    groups, last_day = market_groups(d, f, [(("Tasas", "Rates"), [
        Market("swap2", ("Swap a 2 años", "2-year swap"), lambda d: d("spc_2y"), "bp", 2, "mercados", "chart-x",
               suffix="%", inverted=True)])], b["market_end"], b["week_ref"], b["year_ref"])
    row = groups[0].rows[0]
    assert last_day == pd.Timestamp("2026-12-25") and row.value == "5,20%" and row.dated == ""
    assert row.week.text == "+20 pb" and row.week.tone == RED and row.year.text == "+20 pb"


def test_the_dollar_is_dated_by_its_market_day(tmp_path):
    """The Banco Central dates the observed dollar by the day it applies: the email moves it back to the day of the
    trades it averages."""
    d = setup(tmp_path, CALENDAR)
    w = build_weekly(d, "es", "2026-12-26")
    dollar = next(r for g in w.chile for r in g.rows if r.label == "Dólar observado")
    days = pd.bdate_range("2025-12-01", "2026-12-28")
    # The value dated Monday, December 28 applies then and averages Friday 25's trades in this synthetic series.
    assert dollar.value == "$" + F(ES).num(900 + len(days) - 1, 2)
    assert "rigen el lunes 28 de diciembre" in w.markets_note


def test_a_policy_meeting_shows_the_rate_it_set(tmp_path):
    rows = [{"date": "2026-12-15", "time": "18:00", "source": "BCCh",
             "release": "Reunión de Política Monetaria (RPM) - Comunicado"}]
    days = pd.bdate_range("2025-12-01", "2026-12-28")
    extra = {"tpm": (pd.Series([4.5] * (len(days) - 9) + [4.75] * 9, index=days), "DAILY"),
             "eof_tpm": (pd.Series([4.5], index=[pd.Timestamp("2026-12-10")]), "DAILY")}
    d = setup(tmp_path, rows, extra)
    w = build_weekly(d, "es", "2026-12-19")
    rpm = w.releases[0]
    assert rpm.value == ["TPM 4,75%", "+25 pb"] and rpm.before == ["TPM 4,50%"]
    assert rpm.survey == "EOF del 10 dic: 4,50%" and rpm.has_survey


def test_the_guard_refuses_what_the_site_refuses():
    allowed = ["+19,7% a/a", "jueves 24 dic, 9:00"]
    assert guard.problems("Los precios subieron 19,7% el jueves 24 a las 9:00.", allowed) == []
    assert any("semicolon" in p for p in guard.problems("Uno; dos.", allowed))
    assert any("Econvitals" in p for p in guard.problems("Como en Econvitals.", allowed))
    assert any("forecast" in p for p in guard.problems("El Banco Central subirá la tasa.", allowed))
    assert any("forecast" in p for p in guard.problems("The Fed will cut rates.", allowed))
    assert guard.unknown_numbers("Subieron 19,7% y luego 3,1%.", allowed) == {"3,1"}
    assert guard.unknown_numbers("Ver https://x.cl/2026-12-26/ abajo.", allowed) == set()
    assert any("placeholder" in p for p in guard.problems("Baja: {{manage_url}}", None, reader_copy=True))


def test_the_email_keeps_the_readers_links_and_the_web_copy_does_not(tmp_path):
    d = setup(tmp_path, CALENDAR)
    w = build_weekly(d, "es", "2026-12-26")
    mail, web = render(w), render(w, web_copy=True)
    for placeholder in (UNSUBSCRIBE_LIST, UNSUBSCRIBE_ALL, MANAGE):
        assert placeholder in mail.html and placeholder in mail.text
        assert placeholder not in web.html
    assert guard.problems(visible_text(mail.html), w.strings()) == []
    assert guard.problems(mail.text, w.strings()) == []
    assert "<style>" not in visible_text(mail.html) and "Datos de la semana" in visible_text(mail.html)


def test_an_issue_is_kept_and_its_web_copy_published(tmp_path):
    d = setup(tmp_path, CALENDAR)
    letters = {lang: build_weekly(d, lang, "2026-12-26") for lang in ("es", "en")}
    folder = archive.issue_dir(tmp_path / "emails", "semana", "2026-12-26")
    archive.write_issue(folder, {k: render(v) for k, v in letters.items()},
                        {k: render(v, web_copy=True) for k, v in letters.items()}, {"issue": "2026-12-26"})
    (folder / "img").mkdir()
    (folder / "img" / "chart-ppi-es.png").write_bytes(b"\x89PNG synthetic")
    copied = archive.publish(tmp_path / "emails", tmp_path / "site")
    names = sorted(p.relative_to(tmp_path / "site").as_posix() for p in copied)
    assert names == ["correo/semana/2026-12-26/en/index.html", "correo/semana/2026-12-26/img/chart-ppi-es.png",
                     "correo/semana/2026-12-26/index.html"]


@pytest.mark.skipif(not (ROOT / "data" / "series" / "_meta.csv").exists(), reason="no committed data")
def test_the_weekly_builds_from_the_committed_data():
    d = Data(ROOT / "data" / "series", ROOT / "registry" / "calendar.csv")
    issue = latest_issue(pd.Timestamp.today())
    for lang in ("es", "en"):
        w = build_weekly(d, lang, issue)
        mail = render(w)
        assert guard.problems(visible_text(mail.html), w.strings()) == []
        assert guard.problems(mail.text, w.strings()) == []
        assert w.chile and w.subject
    es, en = build_weekly(d, "es", issue), build_weekly(d, "en", issue)
    assert len(es.releases) == len(en.releases) and len(es.coming) == len(en.coming)
    assert [len(g.rows) for g in es.chile + es.world] == [len(g.rows) for g in en.chile + en.world]
