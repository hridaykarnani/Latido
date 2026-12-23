"""Offline tests for the front page's daily values and the week's note. Every series and calendar row here is
synthetic, made up for the tests."""

from datetime import date

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.front import daily_values, week_note
from chilelatido.tidy import write_meta, write_series


def monthly(start, values):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def setup(tmp_path, calendar_rows):
    root = tmp_path / "series"
    keys = {}

    def put(key, series, freq):
        write_series(key, series, root)
        keys[key] = freq

    days = pd.date_range("2026-11-01", "2027-01-09", freq="D")
    put("uf", pd.Series([40000 + i for i in range(len(days))], index=days, dtype=float), "DAILY")  # published ahead
    bdays = pd.bdate_range("2026-11-02", "2026-12-23")
    put("usd_observed", pd.Series(1000.0, index=bdays), "DAILY")
    put("fx_eur_clp", pd.Series(1080.5, index=bdays), "DAILY")
    put("utm", monthly("2026-11-01", [72440, 72802, 73239]), "MONTHLY")  # January's UTM is out in December
    put("tpm", pd.Series([4.5] * 32 + [4.75] * (len(bdays) - 32), index=bdays), "DAILY")  # a step on Wednesday, Dec 16
    put("cpi_var", monthly("2025-01-01", [0.3] * 22 + [0.6]), "MONTHLY")
    put("cpi_yoy", monthly("2025-01-01", [4.0] * 22 + [4.8]), "MONTHLY")
    put("cpi_core_sv_yoy", monthly("2025-01-01", [3.3] * 22 + [3.4]), "MONTHLY")
    put("imacec", monthly("2024-10-01", [100.0] * 12 + [101.0] * 12 + [99.3]), "MONTHLY")
    put("wages_ir", monthly("2025-01-01", [100.0] * 9 + [101.0] * 12 + [108.7]), "MONTHLY")
    meta = pd.DataFrame({"key": list(keys), "frequency": list(keys.values())}).assign(
        **{c: "" for c in ["code", "title_es", "title_en", "first_date", "last_date", "n_obs", "raw_sha256"]})
    meta["changed_at"] = "2026-12-23T00:08:00+00:00"
    write_meta(meta.set_index("key"), root)
    cal = tmp_path / "calendar.csv"
    pd.DataFrame([{"time": "", "category": "", "url": "", **row} for row in calendar_rows],
                 columns=["date", "time", "source", "category", "release", "url"]).to_csv(cal, index=False)
    return Data(root, cal)


CALENDAR = [
    {"date": "2026-12-01", "source": "BCCh", "release": "IMACEC - octubre 2026"},
    {"date": "2026-12-04", "source": "INE", "release": "Índice de Remuneraciones (IR), período octubre 2026"},
    {"date": "2026-12-07", "source": "INE", "release": "Índice de Precios al Consumidor (IPC), período noviembre 2026"},
]


def test_daily_values_take_today_not_the_future(tmp_path):
    d = setup(tmp_path, CALENDAR)
    es = {v.label: v for v in daily_values(d, F(ES, today=date(2026, 12, 23)), date(2026, 12, 23))}
    assert list(es) == ["UF", "Dólar observado", "Euro", "UTM"]
    assert es["UF"].value == "$40.052,00" and es["UF"].when == "23 dic"  # not January's UF, already published
    assert es["Dólar observado"].value == "$1.000,00" and es["Euro"].value == "$1.080,50"
    assert es["UTM"].value == "$72.802" and es["UTM"].when == "dic 2026"  # December's, not January's
    en = {v.label: v for v in daily_values(d, F(EN, today=date(2026, 12, 23)), date(2026, 12, 26))}
    assert en["Observed dollar"].when == "Dec 23"  # a holiday weekend: the last published day
    assert en["UF"].when == "Dec 26" and en["UF"].value == "$40,055.00"


def test_week_note_says_what_came_out(tmp_path):
    d = setup(tmp_path, CALENDAR)
    note = week_note(d, F(ES, today=date(2026, 12, 8)), date(2026, 12, 8))
    assert note.title == "La semana en datos" and note.span == "Publicaciones del 1 al 8 de diciembre"
    assert note.items[0] == ("El IPC de noviembre subió 0,6% en el mes y 4,8% en 12 meses; sin volátiles, 3,4%.")
    assert note.items[1].startswith("El Imacec de octubre cayó 1,7% respecto de un año antes")
    assert note.items[2] == "Las remuneraciones nominales de octubre subieron 7,6% en 12 meses."  # plural verb
    en = week_note(d, F(EN, today=date(2026, 12, 8)), date(2026, 12, 8))
    assert en.title == "The week in data" and en.span == "Releases from December 1 to 8"
    assert en.items[0] == "The CPI rose 0.6% in November and 4.8% over 12 months; excluding volatile items, 3.4%."


def test_week_note_looks_back_two_weeks_when_quiet(tmp_path):
    d = setup(tmp_path, CALENDAR)
    note = week_note(d, F(ES, today=date(2026, 12, 20)), date(2026, 12, 20))
    # Only the policy rate moved in the last seven days, so the note covers fourteen.
    assert note.days == 14 and note.title == "Las últimas dos semanas en datos"
    assert note.items[0] == ("El Banco Central subió la tasa de política monetaria de 4,50% a 4,75%, vigente desde el "
                             "miércoles 16 de diciembre.")
    assert note.items[1].startswith("El IPC de noviembre")
    assert week_note(d, F(ES, today=date(2027, 3, 1)), date(2027, 3, 1)) is None  # nothing in two weeks
