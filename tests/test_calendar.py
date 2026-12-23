"""Tests for chilelatido.calendar. The HTML and JSON below are synthetic: they copy the
structure of the BCCh and INE pages as inspected in December 2026, with made-up entries."""

from datetime import date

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
