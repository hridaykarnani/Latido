"""Release dates from the calendars and from the first pull that saw a figure (synthetic data)."""

import pandas as pd

from chilelatido.releases import Releases, names_period

CALENDAR = pd.DataFrame([  # synthetic rows in the calendars' formats
    {"date": "2026-11-18", "source": "BCCh", "release": "Cuentas Nacionales Trimestrales - 3er trim 2026"},
    {"date": "2026-12-01", "source": "BCCh", "release": "IMACEC - octubre 2026"},
    {"date": "2026-12-07", "source": "INE", "release": "Índice de Precios al Consumidor (IPC), período noviembre 2026"},
    {"date": "2026-12-10", "source": "BCCh", "release": "Encuesta de Expectativas Económicas (EEE)"},
    {"date": "2026-12-10", "source": "BCCh", "release": "Encuesta de Operadores Financieros (EOF) pre RPM diciembre"},
    {"date": "2026-12-30", "source": "INE", "release": "Empleo Nacional, período septiembre – noviembre 2026"},
    {"date": "2027-01-29", "source": "INE", "release": "Empleo Nacional, período octubre – diciembre 2026"},
    {"date": "2026-10-30", "source": "BCCh", "release": "Índice de precios de vivienda (IPV)"},
    {"date": "2026-07-31", "source": "BCCh", "release": "Índice de precios de vivienda (IPV)"},
])
META = pd.DataFrame(
    [{"key": "ipec", "last_date": "2026-11-01", "last_seen": "2026-12-04T00:17:00+00:00"},
     {"key": "ipsa", "last_date": "2026-10-01", "last_seen": ""}]
).set_index("key")


def ts(text):
    return pd.Timestamp(text)


def test_calendar_matches_the_reference_period():
    r = Releases(CALENDAR, META)
    assert r.lookup("imacec", ts("2026-10-01"), "MONTHLY") == (pd.Timestamp("2026-12-01").date(), "calendar")
    assert r.lookup("gdp_q", ts("2026-07-01"), "QUARTERLY")[0].isoformat() == "2026-11-18"
    assert r.lookup("cpi_yoy", ts("2026-11-01"), "MONTHLY")[0].isoformat() == "2026-12-07"
    # ENE rates are dated by the last month of their rolling quarter.
    assert r.lookup("unemployment", ts("2026-11-01"), "MONTHLY")[0].isoformat() == "2026-12-30"
    assert r.lookup("eee_infl_23m", ts("2026-12-01"), "MONTHLY")[0].isoformat() == "2026-12-10"
    assert r.lookup("eof_tpm_12m", ts("2026-12-10"), "DAILY")[0].isoformat() == "2026-12-10"
    # The IPV appears about four months after its quarter.
    assert r.lookup("ipv", ts("2026-04-01"), "QUARTERLY")[0].isoformat() == "2026-10-30"


def test_fallbacks():
    r = Releases(CALENDAR, META)
    assert r.lookup("tpm", ts("2026-12-22"), "DAILY") == (None, "daily")
    # First seen at 00:17 UTC on December 4 is the evening of December 3 in Santiago.
    assert r.lookup("ipec", ts("2026-11-01"), "MONTHLY")[0].isoformat() == "2026-12-03"
    assert r.lookup("ipec", ts("2026-10-01"), "MONTHLY") == (None, "")  # not the latest any more
    assert r.lookup("ipsa", ts("2026-10-01"), "MONTHLY") == (None, "")
    # No calendar row for this period.
    assert r.lookup("imacec", ts("2026-11-01"), "MONTHLY") == (None, "")


def test_period_names():
    assert names_period("cuentas nacionales trimestrales - 4o trim 2025", ts("2025-10-01"), "QUARTERLY")
    assert names_period("encuesta de credito bancario (ecb) 3er trimestre 2026", ts("2026-07-01"), "QUARTERLY")
    assert not names_period("imacec - octubre 2026", ts("2025-10-01"), "MONTHLY")


def test_ine_commerce_and_industry_releases_match_singular_and_plural_names():
    calendar = pd.DataFrame([  # synthetic rows: INE names the IAC "Índices" in some months
        {"date": "2026-11-30", "source": "INE", "release": "Índice de Actividad del Comercio (IAC), período octubre 2026"},
        {"date": "2026-12-31", "source": "INE", "release": "Índices de Actividad del Comercio (IAC), período noviembre 2026"},
        {"date": "2026-12-31", "source": "INE", "release": "Índice de Producción Industrial (IPI), período noviembre 2026"},
    ])
    r = Releases(calendar, META)
    assert r.lookup("supermarket_sales_real", ts("2026-10-01"), "MONTHLY")[0].isoformat() == "2026-11-30"
    assert r.lookup("supermarket_sales_real", ts("2026-11-01"), "MONTHLY")[0].isoformat() == "2026-12-31"
    assert r.lookup("ine_mining_production", ts("2026-11-01"), "MONTHLY")[0].isoformat() == "2026-12-31"


def test_the_release_day_pull_goes_ahead_only_after_a_site_release():
    # Synthetic calendar: INE's producer prices at 09:00 on December 24, a release the site does not use the same day,
    # and a Banco Central release with no time the day before.
    from datetime import datetime, timedelta, timezone

    from chilelatido.releases import releases_today, updates_site

    calendar = pd.DataFrame({
        "date": ["2026-12-24", "2026-12-24", "2026-12-23"],
        "time": ["09:00", "09:00", ""],
        "source": ["INE", "INE", "BCCh"],
        "category": ["", "", "Cuentas Nacionales"],
        "release": ["Índices de Precios de Productor (IPP), período noviembre 2026",
                    "Molienda de Trigo, período noviembre 2026", "PIB Regional trimestral - 3er trim 2026"],
        "url": ["", "", ""]})
    santiago = timezone(timedelta(hours=-3))
    assert updates_site(calendar["release"][0]) and not updates_site(calendar["release"][1])
    at = lambda day, h, m: datetime(2026, 12, day, h, m, tzinfo=santiago)  # noqa: E731
    assert list(releases_today(calendar, at(24, 9, 15))["release"]) == [calendar["release"][0]]
    assert releases_today(calendar, at(24, 8, 30)).empty  # not out yet
    assert len(releases_today(calendar, at(23, 9, 15))) == 1  # no time listed: counts as out
    assert releases_today(calendar, at(26, 9, 15)).empty
    # UTC input is read in Santiago: 12:15 UTC is 09:15 there.
    assert len(releases_today(calendar, datetime(2026, 12, 24, 12, 15, tzinfo=timezone.utc))) == 1


def test_arrival_lags_bracket_each_releases_delay():
    # Synthetic: November's PPI published at 09:00 on December 24, not in the BDE at the 10:26 check, there at 19:47.
    from chilelatido.releases import arrival_lags

    calendar = pd.DataFrame({"date": ["2026-12-24"], "time": ["09:00"], "source": ["INE"], "category": [""],
                             "release": ["Índices de Precios de Productor (IPP), período noviembre 2026"], "url": [""]})
    arrivals = pd.DataFrame({
        "key": ["ppi_mining", "ppi_total", "usd_observed"],
        "period": ["2026-11-01", "2026-11-01", "2026-12-24"],
        "seen_at": ["2026-12-24T22:47:00+00:00", "2026-12-24T22:47:05+00:00", "2026-12-24T22:47:00+00:00"],
        "not_seen_at": ["2026-12-24T13:26:00+00:00"] * 3})
    lags = arrival_lags(arrivals, calendar, {"ppi_total": "MONTHLY", "ppi_mining": "MONTHLY", "usd_observed": "DAILY"})
    assert len(lags) == 1  # one row per release, from its first series; daily market series have no release
    row = lags.iloc[0]
    assert row["key"] == "ppi_mining" and row["hours_min"] == 1.4 and row["hours_max"] == 10.8


def test_the_rpm_is_marked_but_comes_out_after_the_release_day_pulls():
    # Synthetic row: the RPM statement at 18:00. The calendar marks it (the TPM and the Consejo's tone follow it), but the
    # 9:15 and 11:15 pulls do not count it as out, and the IPoM updates no figure on the site.
    from datetime import datetime, timedelta, timezone

    from chilelatido.releases import releases_today, updates_site
    from chilelatido.site.home import release_page

    rpm = "Reunión de Política Monetaria (RPM) - enero 2027"
    assert updates_site(rpm) and release_page(rpm) == "mercados"
    assert not updates_site("Informe de Política Monetaria (IPoM) - marzo 2027")
    calendar = pd.DataFrame({"date": ["2027-01-26"], "time": ["18:00"], "source": ["BCCh"],
                             "category": ["Política Monetaria"], "release": [rpm], "url": [""]})
    santiago = timezone(timedelta(hours=-3))
    assert releases_today(calendar, datetime(2027, 1, 26, 11, 15, tzinfo=santiago)).empty
    assert len(releases_today(calendar, datetime(2027, 1, 26, 18, 5, tzinfo=santiago))) == 1
