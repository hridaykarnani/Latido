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
