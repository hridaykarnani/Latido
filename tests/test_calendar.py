"""Tests for chilelatido.calendar. The HTML and JSON below are synthetic: they copy the
structure of the BCCh and INE pages as inspected in December 2026, with made-up entries."""

from datetime import date
from pathlib import Path

import pandas as pd

from chilelatido.calendar import Event, merge, parse_bcch_json, parse_bcch_page, parse_ine_agenda

BCCH_HTML = """<html><body>
<ul id="calendarioEstadisticoTabs">
  <li><a class="nav-link active" data-tipo-evento-id="0">Todos</a></li>
  <li><a class="nav-link" data-tipo-evento-id="3">Cuentas Nacionales</a></li>
  <li><a class="nav-link" data-tipo-evento-id="4">Sector Externo</a></li>
</ul>
<select id="_x_selectorAnio" name="_x_anio"><option value="2026" selected>2026</option><option value="2027">2027</option></select>
<div class="col-lg-12" data-mes="1"><div class="calen-estd-month"><h2 class="calen-estd-month-title"> Enero </h2>
<ul class="calen-estd-month-list lista-global">
<li class="d-flex" data-tipo-evento-id="3"><div class="calen-estd-month-number"><span style="--evento-color:#2F9D98;">2</span></div>
<div class="calen-estd-month-text"><div><a href="https://www.bcentral.cl/imacec">IMACEC - noviembre 2025</a></div></div></li>
<li class="d-flex" data-tipo-evento-id="4"><div class="calen-estd-month-number"><span>7</span></div>
<div class="calen-estd-month-text"><div><a href="https://si3.bcentral.cl/a.xls">Comercio exterior - diciembre 2025</a></div>
<div><a href="https://si3.bcentral.cl/b.xls">Comercio exterior semanal</a></div></div></li>
</ul></div></div>
<script>(function() { var resourceURL = 'https://www.bcentral.cl/calendario-estadistico?p_p_id=x&p_p_resource_id=%2FgetEventosPorAnioTipo'; })();</script>
</body></html>"""


def test_bcch_page_gives_resource_categories_year_and_events():
    resource, categories, year, events = parse_bcch_page(BCCH_HTML)
    assert resource.endswith("getEventosPorAnioTipo")
    assert categories == {0: "Todos", 3: "Cuentas Nacionales", 4: "Sector Externo"}
    assert year == 2026
    assert [(e.date, e.category, e.release) for e in events] == [
        ("2026-01-02", "Cuentas Nacionales", "IMACEC - noviembre 2025"),
        ("2026-01-07", "Sector Externo", "Comercio exterior - diciembre 2025"),
        ("2026-01-07", "Sector Externo", "Comercio exterior semanal"),
    ]


def test_bcch_json():
    data = {"tipoEventoId": 0, "meses": [
        {"mes": 1, "grupos": [{"dia": 4, "colorHex": "#2F9D98", "tipoEventoId": 3,
                               "eventos": [{"titulo": "IMACEC - noviembre 2026", "url": "https://www.bcentral.cl/i"}]}]},
        {"mes": 2, "grupos": []},
    ]}
    events = parse_bcch_json(data, 2027, {3: "Cuentas Nacionales"})
    assert events == [Event("2027-01-04", "", "BCCh", "Cuentas Nacionales", "IMACEC - noviembre 2026", "https://www.bcentral.cl/i")]


def test_bcch_json_other_field_names():
    data = {"meses": [{"mes": 3, "grupos": [{"dia": "18", "eventos": [{"nombre": "Cuentas Nacionales", "link": "u", "idTipoEvento": 3}]}]}]}
    assert parse_bcch_json(data, 2027, {3: "CN"})[0].category == "CN"


INE_HTML = """<html><body>
<div class="cuadroMes"><h1 class="tituloMesEaV2"> diciembre</h1>
<div class="eventoAgendaV2"><span class="diaea2"><i></i> 30 </span><span class="horaea2"><i></i> 09:00 </span>
<span class="tituloea2">Empleo Nacional, período septiembre – noviembre 2026</span></div></div>
<div class="cuadroMes"><h1 class="tituloMesEaV2">enero</h1>
<div class="eventoAgendaV2"><span class="diaea2">8</span><span class="horaea2">08:00</span>
<span class="tituloea2">Índice de Precios al Consumidor (IPC), período diciembre 2026</span></div></div>
</body></html>"""


def test_ine_agenda_years_follow_the_months():
    events = parse_ine_agenda(INE_HTML, date(2026, 12, 23))
    assert [(e.date, e.time) for e in events] == [("2026-12-30", "09:00"), ("2027-01-08", "08:00")]
    assert events[1].release.startswith("Índice de Precios al Consumidor")


def test_ine_agenda_in_january_page_fetched_in_december():
    html = INE_HTML.split('<div class="cuadroMes"><h1 class="tituloMesEaV2">enero')[0].replace("diciembre", "enero") + "</body></html>"
    assert parse_ine_agenda(html, date(2026, 12, 31))[0].date.startswith("2027-01")


def test_merge_replaces_fetched_years_and_months_only():
    existing = pd.DataFrame([
        {"date": "2026-01-02", "time": "", "source": "BCCh", "category": "", "release": "old 2026", "url": ""},
        {"date": "2025-05-02", "time": "", "source": "BCCh", "category": "", "release": "kept 2025", "url": ""},
        {"date": "2026-12-30", "time": "09:00", "source": "INE", "category": "", "release": "old INE Dec", "url": ""},
        {"date": "2026-11-27", "time": "09:00", "source": "INE", "category": "", "release": "kept INE Nov", "url": ""},
    ])
    new = [Event("2026-01-05", "", "BCCh", "", "new 2026"), Event("2026-12-30", "09:00", "INE", "", "new INE Dec")]
    out = merge(existing, new, bcch_years=[2026], ine_months=["2026-12"])
    assert sorted(out["release"]) == ["kept 2025", "kept INE Nov", "new 2026", "new INE Dec"]


# INE's yearly calendar: an excerpt of the real 2026 PDF's text, as pypdf extracts it in layout mode.
INE_YEAR = Path(__file__).parent / "fixtures" / "ine_calendar_2026_excerpt.txt"


def test_ine_year_reads_monthly_products_with_periods():
    from chilelatido.calendar import parse_ine_year

    events = parse_ine_year(INE_YEAR.read_text(encoding="utf-8"))
    cpi = [e for e in events if e.release.startswith("Índice de Precios al Consumidor (IPC)")]
    assert len(cpi) == 12
    assert (cpi[-1].date, cpi[-1].time, cpi[-1].source) == ("2026-12-07", "08:00", "INE")
    assert cpi[-1].release == "Índice de Precios al Consumidor (IPC), período noviembre 2026"
    jobs = [e for e in events if e.release.startswith("Empleo Nacional")]
    assert jobs[1].release == "Empleo Nacional, período noviembre 2025 – enero 2026"
    assert jobs[-1].date == "2026-12-30"
    # "31Período" on one line: the vital-statistics row still reads.
    assert any(e.release.startswith("Estadísticas Vitales Coyunturales") for e in events)
    # Rows that are not one day per month are left out (the transport-cost index, informality).
    assert not any("Costos del Transporte" in e.release or "Informalidad" in e.release for e in events)


def test_period_labels_and_titles():
    from chilelatido.calendar import period_text, spanish_title

    assert period_text("sept-26") == ("septiembre 2026", 2026, 9)
    assert period_text("OND 25") == ("octubre – diciembre 2025", 2025, 12)
    assert period_text("DEF 26") == ("diciembre 2025 – febrero 2026", 2026, 2)
    assert period_text("NDE 25") == ("noviembre 2025 – enero 2026", 2026, 1)
    assert period_text("xyz") is None
    assert spanish_title("ÍNDICES DE REMUNERACIONES Y COSTOS LABORALES (IR-ICL)") == \
        "Índices de Remuneraciones y Costos Laborales (IR-ICL)"


def test_merge_replaces_ine_years_then_agenda_months():
    import pandas as pd

    from chilelatido.calendar import Event, merge

    existing = pd.DataFrame([
        {"date": "2026-11-06", "time": "", "source": "INE", "category": "", "release": "old", "url": ""},
        {"date": "2025-12-05", "time": "", "source": "INE", "category": "", "release": "kept", "url": ""},
    ])
    year = [Event("2026-11-06", "08:00", "INE", "", "IPC, período octubre 2026"),
            Event("2026-12-07", "08:00", "INE", "", "IPC, período noviembre 2026")]
    out = merge(existing, year, bcch_years=[], ine_months=[], ine_years=[2026])
    assert set(out["release"]) == {"kept", "IPC, período octubre 2026", "IPC, período noviembre 2026"}
    agenda = [Event("2026-12-07", "08:00", "INE", "", "Índice de Precios al Consumidor (IPC), período noviembre 2026")]
    out = merge(out, agenda, bcch_years=[], ine_months=["2026-12"])
    december = out[out["date"].str.startswith("2026-12")]
    assert list(december["release"]) == ["Índice de Precios al Consumidor (IPC), período noviembre 2026"]


def test_bcch_rows_get_the_agenda_time_and_other_rows_keep_theirs():
    from chilelatido.calendar import BCCH_TIME, COLUMNS, with_bcch_times

    calendar = pd.DataFrame([  # synthetic rows
        ["2027-01-04", "", "BCCh", "Cuentas Nacionales", "IMACEC - noviembre 2026", ""],
        ["2027-01-26", "18:00", "BCCh", "Política Monetaria", "Reunión de Política Monetaria (RPM) - enero 2027", ""],
        ["2027-01-08", "08:00", "INE", "", "Índice de Precios al Consumidor (IPC), período diciembre 2026", ""],
        ["2027-01-29", "", "INE", "", "Una publicación sin hora", ""],
    ], columns=COLUMNS)
    assert list(with_bcch_times(calendar)["time"]) == [BCCH_TIME, "18:00", "08:00", ""]
    assert BCCH_TIME == "08:30"


def test_the_policy_calendar_holds_2027s_meetings_and_reports():
    # The real registry file: the Banco Central's 2027 policy calendar, as published on its press page.
    from datetime import timedelta

    from chilelatido.calendar import POLICY_CALENDAR, policy_events

    events = policy_events(POLICY_CALENDAR)
    rpm = [e for e in events if "(RPM)" in e.release and e.date.startswith("2027")]
    ipom = [e for e in events if "(IPoM)" in e.release and e.date.startswith("2027")]
    assert [e.date for e in rpm] == ["2027-01-26", "2027-03-30", "2027-04-27", "2027-06-15", "2027-07-27", "2027-08-31",
                                     "2027-10-26", "2027-12-14"]
    assert [e.date for e in ipom] == ["2027-03-31", "2027-06-16", "2027-09-01", "2027-12-15"]
    assert {e.time for e in rpm} == {"18:00"} and {e.time for e in ipom} == {"09:00"}
    assert all(e.source == "BCCh" and date.fromisoformat(e.date).weekday() < 5 for e in events)
    rpm_days = {e.date for e in rpm}
    assert all((date.fromisoformat(e.date) - timedelta(days=1)).isoformat() in rpm_days for e in ipom)  # the day after


def test_policy_rows_come_back_after_the_bcch_year_is_read_again():
    from chilelatido.calendar import COLUMNS, Event, merge, with_bcch_times

    policy = [Event("2027-01-26", "18:00", "BCCh", "Política Monetaria", "Reunión de Política Monetaria (RPM) - enero 2027")]
    calendar = merge(pd.DataFrame(columns=COLUMNS), policy, bcch_years=[], ine_months=[])
    fetched = [Event("2027-01-04", "", "BCCh", "Cuentas Nacionales", "IMACEC - noviembre 2026")]
    calendar = merge(calendar, fetched, bcch_years=[2027], ine_months=[])  # reading 2027 again drops its BCCh rows
    assert list(calendar["release"]) == ["IMACEC - noviembre 2026"]
    calendar = merge(with_bcch_times(calendar), policy, bcch_years=[], ine_months=[])  # as build_calendar.py does
    assert list(zip(calendar["date"], calendar["time"])) == [("2027-01-04", "08:30"), ("2027-01-26", "18:00")]
