"""Render the site: the home page, five section pages, the calendar and the methods, each in Spanish and English."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from chilelatido.calendar import MONTHS as MONTHS_ES
from chilelatido.calendar import read_calendar
from chilelatido.ene_flows import with_adjusted
from chilelatido.site.charts import safe_json
from chilelatido.site.data import ROOT, Data
from chilelatido.site.fmt import EN, ES, SITE, F
from chilelatido.site.home import (Panel, Tile, Table, Upcoming, q_activity, q_inflation, q_labor, q_policy, recent_releases,
                                   tables, tiles, upcoming)
from chilelatido.site.sections import Page, section_pages

SITE_DIR = ROOT / "site"
REPO = "https://github.com/hridaykarnani/Latido"
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]

# The menu: page slug, Spanish label, English label.
NAV = [
    ("", "Inicio", "Home"),
    ("actividad", "Actividad", "Activity"),
    ("empleo", "Empleo", "Jobs"),
    ("inflacion", "Inflación", "Inflation"),
    ("mercados", "Mercados", "Markets"),
    ("comercio", "Comercio", "Trade"),
    ("fiscal", "Fiscal", "Fiscal"),
    ("riesgos", "Riesgos", "Risks"),
    ("internacional", "Internacional", "International"),
    ("calendario", "Calendario", "Calendar"),
    ("metodos", "Métodos", "Methods"),
    ("acerca", "Acerca de", "About"),
]


@dataclass
class NavItem:
    href: str
    label: str
    active: bool


@dataclass
class Home:
    tiles: list[Tile]
    upcoming: list[Upcoming]
    questions: list[Panel]
    tables: list[Table]
    recent: list = field(default_factory=list)
    compass: list = field(default_factory=list)  # the activity-and-inflation two-by-two (chilelatido.site.composite)
    week: object = None  # "Datos de la semana" (chilelatido.site.front.week_note), or None
    howto: tuple = ()  # (heading, what the page holds, how to use it): the opening (chilelatido.site.front.how_to)


@dataclass
class CalendarMonth:
    label: str
    items: list[Upcoming]


@dataclass
class CalendarPage:
    title: str
    intro: str
    months: list[CalendarMonth]
    note: str
    recent: list = field(default_factory=list)  # figures on the site released in the last three weeks


@dataclass
class ContactForm:
    """A form whose answers FormSubmit (formsubmit.co) emails to ``CONTACT_EMAIL``. The first answer it receives sends
    the address a confirmation email: until its owner confirms, answers are held. Readers come back to ``next_url``
    (with ?enviado=1, which shows the thank-you note)."""

    action: str
    next_url: str
    subject: str
    lang: str
    labels: dict  # name, email, kind, page, optional, message, send, privacy, thanks, trap
    kinds: list[str]
    pages: list[str]


@dataclass
class Topic:
    id: str
    title: str
    paragraphs: list[str]
    items: list[str] = field(default_factory=list)
    form: ContactForm | None = None
    fold: str = ""  # when set, the items sit in a closed disclosure with this label


@dataclass
class MethodsPage:
    title: str
    intro: str
    topics: list[Topic]


@dataclass
class Version:
    lang: str
    s: dict
    nav: list[NavItem]
    anchor: str  # prefix of in-page ids: "" in Spanish, "en-" in English
    home: str  # link to the home page in this language
    page: object = None
    extra: dict = field(default_factory=dict)


def page_charts(vs: list[Version]):
    """Every chart on a page, in both languages (home questions and section panels)."""
    for v in vs:
        page = v.page
        panels = list(getattr(page, "questions", []) or []) + list(getattr(page, "compass", []) or [])
        for section in getattr(page, "sections", []) or []:
            panels += list(section.panels)
        for panel in panels:
            for chart in panel.charts:
                if getattr(chart, "is_picker", False) or getattr(chart, "is_tool", False):
                    continue
                yield from (chart.views if chart.is_switch else [chart])


def page_tools(vs: list[Version]) -> dict:
    """The numbers the page's calculators use (chilelatido.site.tools), once for both languages, keyed by tool."""
    store: dict = {}
    for v in vs:
        for section in getattr(v.page, "sections", []) or []:
            for panel in section.panels:
                for item in panel.charts:
                    if getattr(item, "is_tool", False):
                        store.setdefault(item.key, item.data)
    return store


def share_chart_data(charts) -> dict:
    """Move each series' encoded data (``t`` and ``v``) out of the charts into one store for the page, keyed by its
    content. The Spanish and English versions of a chart carry the same numbers, so the page stores them once; each
    chart's rendered spec (``page_spec``) points at its entries with ``d``."""
    import hashlib

    store: dict[str, dict] = {}

    def move(items: list) -> list:
        moved = []
        for item in items:
            if "t" in item and "v" in item:
                payload = json.dumps([item["t"], item["v"]], separators=(",", ":"))
                key = hashlib.sha1(payload.encode()).hexdigest()[:12]
                store[key] = {"t": item["t"], "v": item["v"]}
                item = {k: v for k, v in item.items() if k not in ("t", "v")} | {"d": key}
            moved.append(item)
        return moved

    for chart in charts:
        spec = dict(chart.spec)
        spec["series"] = move(spec.get("series", []))
        if "pool" in spec:  # every choice a picker offers (chilelatido.site.charts.Picker), stored once too
            spec["pool"] = move(spec["pool"])
        if "fixed" in spec:  # the series a picker's charts always draw (a gray reference)
            spec["fixed"] = move(spec["fixed"])
        chart.page_spec = spec
    return store


def href(prefix: str, slug: str, lang: str, anchor: str = "") -> str:
    """A link from a page at depth ``prefix`` to ``slug``, keeping the language in the query string."""
    path = f"{prefix}{slug}/" if slug else (prefix or "./")
    return path + ("?lang=en" if lang == "en" else "") + anchor


def nav(prefix: str, current: str, lang: str) -> list[NavItem]:
    return [NavItem(href(prefix, slug, lang), es if lang == "es" else en, slug == current) for slug, es, en in NAV]


def santiago(moment: datetime) -> datetime:
    """A UTC moment in Santiago's time (the page's dates are Chilean dates)."""
    try:
        from zoneinfo import ZoneInfo

        return moment.astimezone(ZoneInfo("America/Santiago"))
    except Exception:  # no time-zone database: Chile's summer offset
        from datetime import timedelta

        return moment.astimezone(timezone(timedelta(hours=-3)))


def strings(f: F, as_of: datetime | None, now: datetime) -> dict:
    stamp = lambda x: f"{f.day(pd.Timestamp(x.date()))}, {x:%H:%M} UTC"  # noqa: E731
    return {
        "subtitle": f.t("Indicadores Económicos de Chile", "Economic Indicators for Chile"),
        "dateline": f.t(f"Datos al {f.long_day(santiago(as_of).date())}",
                        f"Data as of {f.long_day(santiago(as_of).date())}") if as_of else "",
        "skip": f.t("Ir al contenido", "Skip to content"),
        "headline_note": f.t("Último dato de cada indicador, con su evolución reciente",
                             "Each indicator's latest reading and its recent path"),
        "as_of": f.t(f"Datos al {stamp(as_of)}", f"Data as of {stamp(as_of)}") if as_of else "",
        "as_of_short": f.t(f"Datos al {f.day(pd.Timestamp(as_of.date()))}", f"Data as of {f.day(pd.Timestamp(as_of.date()))}") if as_of else "",
        "nav_label": f.t("Secciones", "Sections"),
        "on_this_page": f.t("En esta página", "On this page"),
        "headline": f.t("Cifras principales", "Headline numbers"),
        "download_csv": f.t("Descargar los datos (CSV)", "Download the data (CSV)"),
        # Chart tools (charts.js): the image and the link, with what they say once done.
        "tool_png": f.t("Descargar imagen (PNG)", "Download image (PNG)"),
        "tool_copy": f.t("Copiar imagen", "Copy image"),
        "tool_link": f.t("Copiar enlace", "Copy link"),
        "tool_linked": f.t("Enlace copiado", "Link copied"),
        "tool_copied": f.t("Imagen copiada", "Image copied"),
        "tool_nocopy": f.t("Este navegador no permite copiar imágenes. Use Descargar imagen.",
                           "This browser cannot copy images. Use Download image."),
        "tool_failed": f.t("No se pudo. Inténtelo de nuevo.", "That did not work. Please try again."),
        "view_label": f.t("Ver como", "Show as"),
        "search_label": f.t("Buscar un indicador", "Search for an indicator"),
        "search_placeholder": f.t("Buscar indicador", "Search indicators"),
        "search_none": f.t("Nada coincide con esa búsqueda.", "Nothing matches that search."),
        "search_found": f.t("{n} resultados", "{n} results"),
        # The kinds of result, in the order the index codes them: c p r s g t.
        "search_kinds": f.t("Gráfico|Panel|Tabla|Sección|Página|Cifra", "Chart|Panel|Table|Section|Page|Figure"),
        "coming_up": f.t("Próximas publicaciones", "Coming up"),
        "just_out": f.t("Recién publicado", "Just out"),
        "just_out_note": f.t("Cifras de este sitio publicadas en las últimas tres semanas, según la columna Publicado de las tablas. "
                             "«Esperado»: la mediana de la EEE para el Imacec y de la EOF para el IPC.",
                             "Figures on this site released in the last three weeks, as the tables' Released column dates them. "
                             "“Expected”: the EEE's median for the IMACEC and the EOF's for the CPI."),
        "coming_note": f.t("Publicaciones de los próximos 14 días que actualizan cifras de este sitio, según los calendarios del "
                           "Banco Central y del INE (hora de Santiago cuando la fuente la informa). Esperado: la mediana de "
                           "la encuesta del Banco Central que pregunta por esa cifra, la EEE para el Imacec y la EOF para el IPC.",
                           "Releases in the next 14 days that update numbers on this site, from the Banco Central's and INE's "
                           "calendars (Santiago time where the source gives it). Expected: the median of the Banco Central "
                           "survey that asks about that figure, the EEE for the IMACEC and the EOF for the CPI."),
        "on_site": f.t("en el sitio", "on this site"),
        "only_site": f.t("Ver solo las que usa este sitio", "Show only those this site uses"),
        "show_all": f.t("Ver todas", "Show all"),
        "full_calendar": f.t("Calendario completo", "Full calendar"),
        "subscribe": f.t("Suscribirse a las publicaciones que actualizan el sitio (.ics, para Google, Apple u Outlook)",
                         "Subscribe to the releases that update the site (.ics, for Google, Apple or Outlook)"),
        "four_questions": f.t("Cómo va la economía", "How the economy is doing"),
        "ledger_key": f.t("a/a: frente al mismo período del año anterior. t/t: frente al trimestre anterior. m/m: frente "
                          "al mes anterior. desest.: desestacionalizado. pp: puntos porcentuales.",
                          "y/y: against the same period a year earlier. q/q: against the previous quarter. m/m: against "
                          "the previous month. s.a.: seasonally adjusted. pp: percentage points."),
        "expected": f.t("Esperado", "Expected"),
        "latest": f.t("Últimos datos", "Latest readings"),
        "data_table": f.t("Tabla de datos", "Data table"),
        "th": [f.t("Indicador", "Indicator"), f.t("Último", "Latest"), f.t("Período", "Period"), f.t("Cambio", "Change"),
               f.t("Publicado", "Released")],
        "released_note": f.t(
            "Publicado: fecha de publicación según los calendarios del Banco Central y del INE o, si no figura en ellos, el día en "
            "que la cifra llegó a la base de datos del Banco Central. Las series de mercado se publican a diario.",
            "Released: the release date in the Banco Central's and INE's calendars or, where they do not list it, the day the "
            "figure reached the Banco Central's database. Market series are published daily."),
        "chart_hint": f.t("Use las flechas izquierda y derecha para leer valores. La tabla de datos debajo los lista.",
                          "Use the left and right arrow keys to read values. The data table below lists them."),
        # The Banco Central allows reuse with credit and a note that the transformations are ours: the last sentence.
        "footer_source": f.t("Fuentes: Banco Central de Chile, Instituto Nacional de Estadísticas, Dirección de Presupuestos, "
                             "Superintendencia de Pensiones, Comisión para el Mercado Financiero, Comisión Nacional de Energía, "
                             "Dirección del Trabajo, Bolsa de Santiago, Banco Central de Reserva del Perú, Fondo Monetario "
                             "Internacional, Cboe, FRED y Coinbase. Las transformaciones son de Latido.",
                             "Sources: Banco Central de Chile, Instituto Nacional de Estadísticas, Dirección de Presupuestos, "
                             "Superintendencia de Pensiones, Comisión para el Mercado Financiero, Comisión Nacional de Energía, "
                             "Dirección del Trabajo, Bolsa de Santiago, Banco Central de Reserva del Perú, the International "
                             "Monetary Fund, Cboe, FRED and Coinbase. The transformations are Latido's."),
        "footer_more": f.t("Para más información, revisar", "For more information, see"),
        "methods": f.t("Métodos", "Methods"),
        "footer_claude": f.t("Claude, el modelo de IA de Anthropic, construye y mantiene este sitio con poca supervisión humana.",
                             "Claude, Anthropic's AI model, builds and maintains this site with little human supervision."),
        "code": f.t("Código", "Code"),
        "footer_mail": f.t("Recibe Datos de la semana por correo los sábados:", "Get This week's data by email on Saturdays:"),
        "footer_mail_link": f.t("suscríbete", "subscribe"),
        "built": f.t(f"Página generada el {stamp(now)}", f"Page built {stamp(now)}"),
        "key_release": f.t("Principal", "Key"),
    }


# ---------------------------------------------------------------- calendar and methods


def ine_missing_years(calendar_path: Path, today, days: int) -> list[int]:
    """Years inside the window for which the calendar has no INE release yet."""
    cal = read_calendar(calendar_path)
    start = pd.Timestamp(today)
    years = sorted({start.year, (start + pd.Timedelta(days=days)).year})
    have = set(cal.loc[cal["source"] == "INE", "date"].str[:4]) if not cal.empty else set()
    return [y for y in years if str(y) not in have]


def calendar_page(calendar_path: Path, today, f: F, days: int = 60, d: Data | None = None) -> CalendarPage:
    items = upcoming(calendar_path, today, f, days=days, limit=None, key_only=False, d=d)
    months: list[CalendarMonth] = []
    for item in items:
        when = pd.Timestamp(item.date)
        label = f"{(MONTHS_ES if f.es else MONTHS_EN)[when.month - 1].capitalize()} {when.year}"
        if not months or months[-1].label != label:
            months.append(CalendarMonth(label, []))
        months[-1].items.append(item)
    intro = f.t(f"Las cifras de este sitio publicadas en las últimas tres semanas y todas las publicaciones del Banco Central y "
                f"del INE de los próximos {days} días. Las marcadas «en el sitio» actualizan cifras de Latido. Las demás son "
                "estadísticas que el sitio todavía no sigue.",
                f"The figures on this site released in the last three weeks, and every Banco Central and INE release in the next "
                f"{days} days. Those marked “on this site” update numbers on Latido. The rest are statistics the site does not "
                "follow yet.")
    for year in ine_missing_years(calendar_path, today, days):
        intro += f.t(f" El INE aún no publica su calendario {year} (suele hacerlo a fines de diciembre). Sus fechas de "
                     f"{year} aparecerán aquí cuando lo haga.",
                     f" INE has not published its {year} calendar yet (it usually does in late December). Its {year} "
                     "dates will appear here when it does.")
    return CalendarPage(
        f.t("Calendario", "Calendar"),
        intro,
        months,
        f.t("Banco Central: calendario estadístico, a las 8:30 según su agenda semanal, y calendario de política monetaria "
            "y financiera (comunicados de la RPM y la RPF desde las 18:00, IPoM e IEF a las 9:00). INE: calendario anual y "
            "agenda del mes. Todas las horas son de Santiago. Los nombres de las publicaciones quedan en castellano.",
            "Banco Central: statistical calendar, at 8:30 as its weekly agenda gives them, and its monetary and financial "
            "policy calendar (RPM and RPF statements from 18:00, the IPoM and the IEF at 9:00). INE: yearly calendar and the "
            "month's agenda. All times are Santiago's. Release names stay in Spanish."),
        recent_releases(d, f, pd.Timestamp(today)) if d is not None else [],
    )


def contribution_check(d: Data, f: F) -> tuple[str, str]:
    """The latest month's sum of division contributions against INE's published 12-month change."""
    from chilelatido.site.sections import division_contributions

    month, rows = division_contributions(d)
    published = d("cpi_yoy")
    if not rows or published is None or month not in published.index:
        return "", ""
    total, official = sum(r[3] for r in rows), float(published.loc[month])
    when = f.period(month, "MONTHLY")
    return (f" (con los datos de {when}, {f.num(total, 2)} frente al {f.pct(official)} publicado por el INE)",
            f" (with {when} data, {f.num(total, 2)} against the {f.pct(official)} INE published)")


def components_fit(d: Data, f: F) -> tuple[str, str]:
    """How well each CPI basket's fitted combination of the components matches the headline, for Métodos."""
    from chilelatido.site.cpi_parts import LINKS, MAX_FIT_GAP, basket_weights, contributions, inputs

    frame = inputs(d)
    if frame is None:
        return "", ""
    weights = basket_weights(frame)
    if not weights:
        return "", ""
    kept = [(LINKS[k].year, gap) for k, (_, gap) in sorted(weights.items()) if gap <= MAX_FIT_GAP]
    dropped = [LINKS[k].year for k, (_, gap) in sorted(weights.items()) if gap > MAX_FIT_GAP]
    gaps_es = ", ".join(f"{year}: {f.num(gap, 4)}%" for year, gap in kept)
    gaps_en = ", ".join(f"{year}: {f.num(gap, 4)}%" for year, gap in kept)
    out_es = (f" La canasta {' y '.join(str(y) for y in dropped)} se aleja más de {f.num(MAX_FIT_GAP, 2)}% y queda fuera."
              if dropped else "")
    out_en = (f" The {' and '.join(str(y) for y in dropped)} basket misses by more than {f.num(MAX_FIT_GAP, 2)}% and is "
              f"left out." if dropped else "")
    parts = contributions(d)
    off = float((parts["total"] - parts["headline"]).abs().max()) if parts is not None else float("nan")
    return (f" Con los datos actuales, la mayor diferencia entre el IPC y la combinación ajustada, como porcentaje del "
            f"índice, es por canasta: {gaps_es}.{out_es} Por eso los aportes suman la inflación del empalme con una "
            f"diferencia de a lo más {f.num(off, 2)} pp.",
            f" With the current data, the largest gap between the CPI and the fitted combination, as a share of the index, "
            f"is by basket: {gaps_en}.{out_en} So the contributions add up to the splice's inflation within "
            f"{f.num(off, 2)} pp.")


def verification_topic(f: F, checks: dict | None) -> Topic | None:
    """What scripts/check_measures.py found: each measure rebuilt on its own against the site."""
    if not checks or not checks.get("results"):
        return None
    t = f.t
    when = pd.Timestamp(checks["checked_at"]).tz_convert("America/Santiago")
    folders: dict[str, list[dict]] = {}
    for r in checks["results"]:
        if r["status"] != "skipped":
            folders.setdefault(r["folder"], []).append(r)
    matched = sum(all(r["status"] == "ok" for r in rows) for rows in folders.values())
    benchmarks = checks.get("benchmarks", [])
    # Only what fails is listed: when everything matches, one sentence says so (Hriday, December 24).
    items = []
    for rows in folders.values():
        if not all(r["status"] == "ok" for r in rows):
            items.append(t(f"{rows[0]['title_es']}: no coincide.", f"{rows[0]['title_en']}: does not match."))
    for b in benchmarks:
        if not b["ok"]:
            month = f.period(pd.Timestamp(b["date"]), "MONTHLY")
            items.append(t(f"{b['label_es']} ({month}): {f.num(b['ours'], 2)} frente a {f.num(b['official'], 2)}, fuera de "
                           f"la tolerancia de {f.num(b['tolerance'], 2)}.",
                           f"{b['label_en']} ({month}): {f.num(b['ours'], 2)} against {f.num(b['official'], 2)}, outside "
                           f"the {f.num(b['tolerance'], 2)} tolerance."))
    stamp = f"{f.day(when.date())}, {when:%H:%M}"
    passed = sum(1 for b in benchmarks if b["ok"])
    if not items:
        official_es = ("" if not passed else " y la comparación con una cifra oficial" if passed == 1
                       else f" y las {passed} comparaciones con cifras oficiales")
        official_en = ("" if not passed else ", and so does the comparison with an official figure" if passed == 1
                       else f", and so do the {passed} comparisons with official figures")
        result = t(f"Última verificación: {stamp}. Coinciden las {len(folders)} medidas{official_es}.",
                   f"Last check: {stamp}. All {len(folders)} measures match{official_en}.")
    else:
        result = t(f"Última verificación: {stamp}. Coinciden {matched} de {len(folders)} medidas. Fallan:",
                   f"Last check: {stamp}. {matched} of {len(folders)} measures match. Failing:")
    return Topic("verificacion", t("Verificación", "Verification"), [
        t("Cada medida propia del sitio se recalcula por separado, con código independiente (la carpeta measures/ del "
          "repositorio), y se compara con lo que muestra el sitio antes de cada publicación.",
          "Each of the site's own measures is rebuilt separately, with independent code (the repository's measures/ "
          "folder), and compared with what the site shows before every publication."),
        result,
    ], items)


def _source(path: Path) -> dict:
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        return {}


def data_status_topic(f: F, d: Data) -> Topic | None:
    """How recent each source is: the latest period on file and when it was read."""
    t = f.t
    root = d.root.parent
    items = []

    def read_on(stamp: str) -> str:
        return f.day(pd.Timestamp(stamp).tz_convert("America/Santiago").date()) if stamp else "–"

    if not d.meta.empty:
        when, checked = d.as_of(), d.checked_at()
        if checked:
            items.append(t(f"Banco Central de Chile (BDE): {len(d.meta)} series, revisadas por última vez el "
                           f"{read_on(checked)}. La última consulta con datos nuevos fue el {read_on(when)}.",
                           f"Banco Central de Chile (BDE): {len(d.meta)} series, last checked on {read_on(checked)}. "
                           f"The last query with new data was on {read_on(when)}."))
        else:
            items.append(t(f"Banco Central de Chile (BDE): {len(d.meta)} series. La última consulta con datos nuevos fue "
                           f"el {read_on(when)}.",
                           f"Banco Central de Chile (BDE): {len(d.meta)} series. The last query with new data was on "
                           f"{read_on(when)}."))
    products = _source(root / "ine" / "cpi_products_source.json")
    if products.get("last_month"):
        month = f.period(pd.Timestamp(products["last_month"] + "-01"), "MONTHLY")
        items.append(t(f"INE, IPC por producto: hasta {month} (leído el {read_on(products.get('retrieved_at', ''))}).",
                       f"INE, CPI by product: through {month} (read on {read_on(products.get('retrieved_at', ''))})."))
    micro = _source(root / "ine" / "cpi_microdata_source.json")
    if micro.get("last_month"):
        month = f.period(pd.Timestamp(micro["last_month"] + "-01"), "MONTHLY")
        items.append(t(f"INE, microdatos de precios del IPC: hasta {month} (el INE los publica con algunos meses de rezago).",
                       f"INE, CPI price microdata: through {month} (INE publishes them a few months late)."))
    ene = _source(root / "ine" / "ene_source.json").get("underutilization", {})
    if ene.get("last_month"):
        quarter = f.rolling_quarter(pd.Timestamp(ene["last_month"]))
        items.append(t(f"INE, cuadros de la Encuesta Nacional de Empleo: hasta el trimestre {quarter} "
                       f"(leídos el {read_on(ene.get('retrieved_at', ''))}).",
                       f"INE, employment survey tables: through the {quarter} quarter "
                       f"(read on {read_on(ene.get('retrieved_at', ''))})."))
    flows_path = root / "ine" / "ene_flows.csv"
    if flows_path.exists():
        flows = pd.read_csv(flows_path)
        if not flows.empty:
            quarter = f.rolling_quarter(pd.Timestamp(flows["month"].max()))
            read = read_on(_source(root / "ine" / "ene_flows_source.json").get("retrieved_at", ""))
            items.append(t(f"INE, bases de datos de la ENE (flujos): hasta el trimestre {quarter} (leídas el {read}).",
                           f"INE, employment survey databases (flows): through the {quarter} quarter (read on {read})."))
    sp = _source(root / "sp" / "source.json")
    if sp.get("last_month"):
        month = f.period(pd.Timestamp(sp["last_month"] + "-01"), "MONTHLY")
        items.append(t(f"Superintendencia de Pensiones, cotizantes: hasta {month} (unos siete meses de rezago).",
                       f"Superintendencia de Pensiones, contributors: through {month} (about seven months late)."))
    claims = _source(root / "sp" / "claims_source.json")
    if claims.get("last_month"):
        month = f.period(pd.Timestamp(claims["last_month"] + "-01"), "MONTHLY")
        items.append(t(f"Superintendencia de Pensiones, solicitudes del seguro de cesantía: hasta {month}.",
                       f"Superintendencia de Pensiones, unemployment-insurance claims: through {month}."))
    pay = _source(root / "sp" / "pay_source.json")
    if pay.get("last_month"):
        month = f.period(pd.Timestamp(pay["last_month"] + "-01"), "MONTHLY")
        items.append(t(f"Superintendencia de Pensiones, remuneración imponible: hasta {month}.",
                       f"Superintendencia de Pensiones, taxable pay: through {month}."))
    trigger = d.sp_trigger()
    if trigger is not None:
        quarter = f.rolling_quarter(trigger.index[-1])
        items.append(t(f"Superintendencia de Pensiones, gatillo de los giros adicionales: hasta el trimestre {quarter}.",
                       f"Superintendencia de Pensiones, extra-payments trigger: through the {quarter} quarter."))
    for path, es, en in ((root / "dt" / "dismissals.csv", "Dirección del Trabajo, cartas de aviso de término de contrato",
                          "Dirección del Trabajo, termination notices"),
                         (root / "cmf" / "delinquency.csv", "CMF, morosidad de 90 días o más de la banca",
                          "CMF, bank loans 90 days or more overdue")):
        if path.exists():
            months = pd.read_csv(path, usecols=["month"])["month"]
            if len(months):
                month = f.period(pd.Timestamp(months.max()), "MONTHLY")
                items.append(t(f"{es}: hasta {month}.", f"{en}: through {month}."))
    fuel = _source(root / "cne" / "source.json")
    if fuel.get("latest"):
        month = f.period(pd.Timestamp(fuel["latest"] + "-01"), "MONTHLY")
        items.append(t(f"Comisión Nacional de Energía, precios de los combustibles: hasta {month} (leídos el "
                       f"{read_on(fuel.get('read', ''))}).",
                       f"Comisión Nacional de Energía, fuel prices: through {month} (read on {read_on(fuel.get('read', ''))})."))
    embig = d.embig()
    if embig is not None and "chile" in embig and not embig["chile"].dropna().empty:
        day = f.day(embig["chile"].dropna().index[-1].date())
        items.append(t(f"BCRP, spreads EMBIG (JP Morgan): hasta el {day} (unos tres días hábiles de rezago).",
                       f"BCRP, EMBIG spreads (JP Morgan): through {day} (about three business days late)."))
    dipres = _source(root / "dipres" / "source.json")
    if dipres.get("last_year"):
        items.append(t(f"Dirección de Presupuestos, balance estructural: hasta {dipres['last_year']} (cifra de cierre que "
                       f"se publica a mediados del año siguiente. Leído el {read_on(dipres.get('retrieved_at', ''))}).",
                       f"Budget office (Dipres), structural balance: through {dipres['last_year']} (a closing figure "
                       f"published around the middle of the next year. Read on {read_on(dipres.get('retrieved_at', ''))})."))
    from chilelatido.site.fiscal_parts import projections, report_title

    report, _ = projections(d)
    if report:
        items.append(t(f"Dirección de Presupuestos, proyecciones fiscales: {report_title(f, report)}.",
                       f"Budget office (Dipres), fiscal projections: {report_title(f, report)}."))
    if d.ipsa_source() == "bolsa":
        closes = d.ipsa_daily()
        items.append(t(f"Bolsa de Santiago, cierre oficial del IPSA: del {f.day(closes.index[0].date())} al "
                       f"{f.day(closes.index[-1].date())}.",
                       f"Santiago exchange, the IPSA's official close: from {f.day(closes.index[0].date())} to "
                       f"{f.day(closes.index[-1].date())}."))
    from chilelatido.site.world import world_series

    world = world_series(d)
    for key, es, en in (("vix", "Cboe, VIX", "Cboe, VIX"), ("sp500", "FRED, S&P 500", "FRED, S&P 500"),
                        ("us_10y", "Tesoro de EE.UU. y FRED, bono a 10 años", "US Treasury and FRED, 10-year yield"),
                        ("usd_broad", "Reserva Federal (FRED) y paridades del Banco Central, dólar amplio",
                         "Federal Reserve (FRED) and the Banco Central's parities, broad dollar"),
                        ("copper", "Cochilco, cobre en la Bolsa de Metales de Londres",
                         "Cochilco, copper on the London Metal Exchange"),
                        ("bitcoin", "Coinbase, bitcoin", "Coinbase, bitcoin")):
        if key == "copper" and world.get("copper_from_cochilco") is None:
            continue
        series = world.get(key)
        if series is not None and not series.empty:
            day = f.day(series.index[-1].date())
            items.append(t(f"{es}: hasta el {day}.", f"{en}: through {day}."))
    weo = _source(root / "imf" / "source.json")
    if weo.get("edition"):
        from chilelatido.imf import edition_name

        first = weo.get("first_projection")
        span = t(f", proyecciones desde {first}", f", projections from {first}") if first else ""
        items.append(t(f"FMI, Perspectivas de la economía mundial: edición de {edition_name(True, weo['edition'])}{span} "
                       f"(leída el {read_on(weo.get('updated', ''))}).",
                       f"IMF, World Economic Outlook: {weo['edition']} edition{span} (read on "
                       f"{read_on(weo.get('updated', ''))})."))
    cmf = _source(root / "cmf" / "source.json")
    if cmf.get("last_day"):
        day = f.day(pd.Timestamp(cmf["last_day"]).date())
        items.append(t(f"CMF, valor cuota del fondo que sigue al IPSA: hasta el {day}.",
                       f"CMF, share value of the fund that tracks the IPSA: through {day}."))
    if not d.calendar.empty:
        last = f.day(pd.Timestamp(d.calendar["date"].max()).date())
        items.append(t(f"Calendarios del Banco Central y del INE: {len(d.calendar)} publicaciones, hasta el {last}.",
                       f"Banco Central and INE calendars: {len(d.calendar)} releases, through {last}."))
    if not items:
        return None
    return Topic("estado", t("Estado de los datos", "Data status"), [
        t("Cada fuente llega hasta donde la ha actualizado la institución que la publica.",
          "Each source reaches as far as the institution that publishes it has updated it."),
    ], items, fold=t(f"Ver hasta dónde llega cada una ({len(items)} fuentes)", f"See how far each reaches ({len(items)} sources)"))


GLOSSARY = [  # (Spanish, English), alphabetical in Spanish
    ("BCP, BTP, BCU, BTU: bonos del Banco Central (BC) y de la Tesorería (BT) en pesos (P) o en UF (U).",
     "BCP, BTP, BCU, BTU: Banco Central (BC) and Treasury (BT) bonds in pesos (P) or in UF (U)."),
    ("BDE: Base de Datos Estadísticos del Banco Central de Chile.", "BDE: the Banco Central de Chile's statistical database."),
    ("CVAE: indicador de compraventas por actividad económica, con facturas electrónicas (estadística experimental del Banco Central).",
     "CVAE: purchases and sales by economic activity, from electronic invoices (an experimental Banco Central statistic)."),
    ("EEE: Encuesta de Expectativas Económicas del Banco Central (académicos, consultores y ejecutivos), mensual.",
     "EEE: the Banco Central's Economic Expectations Survey (academics, consultants and executives), monthly."),
    ("ENE: Encuesta Nacional de Empleo del INE, en trimestres móviles.", "ENE: INE's National Employment Survey, in moving quarters."),
    ("EOF: Encuesta de Operadores Financieros del Banco Central, antes y después de cada reunión de política monetaria.",
     "EOF: the Banco Central's Financial Traders Survey, before and after each monetary policy meeting."),
    ("EPU: índice de incertidumbre de política económica, a partir de noticias de prensa.",
     "EPU: economic policy uncertainty index, built from newspaper coverage."),
    ("FBCF: formación bruta de capital fijo, la inversión en construcción y en maquinaria y equipo.",
     "FBCF (GFCF): gross fixed capital formation, investment in construction and in machinery and equipment."),
    ("ICCE: indicadores de crédito comercial entre empresas, con facturas electrónicas (estadística experimental del "
     "Banco Central).",
     "ICCE: indicators of trade credit between firms, from electronic invoices (an experimental Banco Central statistic)."),
    ("IDIE: índice diario de incertidumbre económica del Banco Central.",
     "IDIE: the Banco Central's daily economic uncertainty index."),
    ("Imacec: índice mensual de actividad económica del Banco Central, que anticipa el PIB.",
     "IMACEC: the Banco Central's monthly economic activity index, which previews GDP."),
    ("Imacon: índice mensual de actividad de la construcción de la Cámara Chilena de la Construcción.",
     "IMACON: the Cámara Chilena de la Construcción's monthly construction activity index."),
    ("IMCE: indicador mensual de confianza empresarial (ICARE y Universidad Adolfo Ibáñez). 50 es neutral.",
     "IMCE: monthly business confidence indicator (ICARE and Universidad Adolfo Ibáñez). 50 is neutral."),
    ("INE: Instituto Nacional de Estadísticas.", "INE: Chile's National Statistics Institute."),
    ("IPC: índice de precios al consumidor. Sin volátiles: sin los precios más volátiles (subyacente).",
     "IPC (CPI): consumer price index. Sin volátiles: excluding the most volatile prices (core)."),
    ("IPEC: índice de percepción de la economía de GfK Adimark (consumidores).",
     "IPEC: GfK Adimark's index of consumers' perception of the economy."),
    ("IPP: índice de precios de productor.", "IPP (PPI): producer price index."),
    ("IPSA: índice de las principales acciones de la Bolsa de Santiago.", "IPSA: the Santiago stock exchange's blue-chip index."),
    ("IPV: índice de precios de vivienda del Banco Central.", "IPV: the Banco Central's house price index."),
    ("IVDCM: índice de ventas diarias del comercio minorista (estadística experimental del Banco Central).",
     "IVDCM: daily retail sales index (an experimental Banco Central statistic)."),
    ("pb: puntos base, centésimas de punto porcentual. pp: puntos porcentuales.",
     "bp: basis points, hundredths of a percentage point. pp: percentage points."),
    ("SPC: swaps promedio cámara, contratos sobre la tasa interbancaria a un día.",
     "SPC: overnight index swaps on the interbank rate."),
    ("SU1 a SU4: indicadores de subutilización de la fuerza de trabajo del INE.",
     "SU1 to SU4: INE's labor underutilization indicators."),
    ("TPM: tasa de política monetaria, que fija el Banco Central.", "TPM: the monetary policy rate set by the Banco Central."),
    ("UF: unidad de fomento, una unidad de cuenta reajustada por la inflación. Las tasas en UF son reales.",
     "UF: unidad de fomento, a unit of account indexed to inflation. Rates in UF are real."),
    ("VIX: índice de volatilidad de Cboe, la que las opciones sobre el S&P 500 anticipan para los próximos 30 días.",
     "VIX: Cboe's volatility index, the volatility options on the S&P 500 price in for the next 30 days."),
]


def methods_page(f: F, d: Data | None = None, checks: dict | None = None) -> MethodsPage:
    from chilelatido.site.composite import ACTIVITY as ACTIVITY_SERIES, INFLATION as INFLATION_SERIES, SCALE, equation
    from chilelatido.site.composite import listing, lower_first
    from chilelatido.site.trade import BASE_YEAR

    t = f.t
    scale = f.num(SCALE, 4)
    check_es, check_en = contribution_check(d, f) if d is not None else ("", "")
    fit_es, fit_en = components_fit(d, f) if d is not None else ("", "")
    flows = d.ine("ene_flows") if d is not None else None
    flows_adjusted = flows is not None and not flows.empty and with_adjusted(flows)[1]
    topics = [
        Topic("fuentes", t("Fuentes", "Sources"), [
            t("Casi todas las series vienen de la Base de Datos Estadísticos (BDE) del Banco Central de Chile, que se consulta "
              "con su API. La BDE también publica series del INE, como el IPC, la Encuesta Nacional de Empleo, las ventas "
              "de supermercados y la encuesta mensual de alojamiento turístico, y datos de otros países. Los microdatos del "
              "IPC y el calendario anual vienen directamente del sitio del INE. El empleo formal (cotizantes del seguro de "
              "cesantía), su remuneración imponible y las solicitudes del seguro de cesantía vienen de la Superintendencia "
              "de Pensiones. Los precios de los combustibles en las estaciones, de la Comisión Nacional de Energía. Las "
              "cartas de aviso de término de contrato, de la Dirección del Trabajo, y la morosidad de los créditos "
              "bancarios, de la Comisión para el Mercado Financiero (CMF). El "
              "balance estructural por año viene del libro de gráficos del informe anual de la Dirección de Presupuestos "
              "sobre el balance cíclicamente ajustado, y las metas fiscales, de los decretos de política fiscal.",
              "Almost every series comes from the Banco Central de Chile's statistical database (BDE), read through its API. "
              "The BDE also carries INE series, such as the CPI, the employment survey, supermarket sales and the monthly "
              "survey of tourist accommodation, and data for other countries. The CPI microdata and the yearly release "
              "calendar come straight from INE's website. Formal jobs (unemployment-insurance contributors), their taxable "
              "pay and unemployment-insurance claims come from the Superintendencia de Pensiones. Fuel prices at the pump, "
              "from the Comisión Nacional de Energía. Termination notices, from the Dirección del Trabajo, and bank loan "
              "delinquency, from the Comisión para el Mercado Financiero (CMF). The structural balance by year comes from the chart workbook of the "
              "budget office's (Dipres) yearly report on the cyclically adjusted balance, and the fiscal targets from the "
              "fiscal policy decrees."),
            t("El Banco Central publica el IPSA en su base de datos como promedio mensual. Los cierres diarios son los "
              "oficiales que la Bolsa de Santiago, dueña del índice, publica cada día hábil en su boletín «Resumen de "
              "Mercado». El sitio los lee desde diciembre de 2020 y usa los promedios mensuales del Banco Central para los "
              "años anteriores. A veces un boletín imprime un cierre provisorio (el 14 de septiembre de 2026, 11.272,10 frente "
              "a un cierre oficial de 11.342,39). La variación que imprime el boletín del día siguiente, calculada sobre el "
              "cierre oficial, lo revela, y el sitio usa el cierre que esa variación implica, a menos de 0,01% del oficial. "
              "El índice tiene licencia (de MSCI desde el 1 de septiembre de 2026 y antes de S&P Dow Jones Indices), así que "
              "los cierres se muestran pero no se publican en el repositorio ni se ofrecen para descarga. Si los boletines no "
              "están, el sitio usa una estimación propia: el valor cuota diario del fondo ETF It Now MSCI IPSA, que sigue al "
              "índice y que publica la Comisión para el Mercado Financiero (CMF), escalado cada mes para que su promedio sea "
              "el IPSA mensual del Banco Central. La página dice cuál de las dos muestra.",
              "The Banco Central publishes the IPSA in its database as a monthly average. The daily closes are the official ones "
              "that the Santiago exchange, which owns the index, publishes every trading day in its \"Resumen de Mercado\" "
              "bulletin. The site reads them from December 2020 and uses the Banco Central's monthly averages for earlier "
              "years. Now and then a bulletin prints a provisional close (September 14, 2026: 11,272.10 against an official "
              "11,342.39). The change printed in the next day's bulletin, computed on the official close, reveals it, and the "
              "site uses the close that change implies, within 0.01% of the official one. The index is licensed (MSCI's since "
              "September 1, 2026 and S&P Dow Jones Indices' before), so the closes are shown but neither published in the "
              "repository nor offered for download. Without the bulletins, the site uses a house estimate: the daily share "
              "value of the ETF It Now MSCI IPSA fund, which follows the index, published by the Comisión para el Mercado "
              "Financiero (CMF), scaled each month so that its average is the Banco Central's monthly IPSA. The page says "
              "which of the two it shows."),
            t("Los spreads soberanos (EMBIG de JP Morgan) los publica el Banco Central de Reserva del Perú en BCRPData, que "
              "permite reproducir sus datos citando la fuente. No hay una fuente pública de los CDS soberanos de Chile: son "
              "datos comerciales.",
              "Sovereign spreads (JP Morgan's EMBIG) are published by Peru's central bank in BCRPData, which allows its data "
              "to be reproduced with the source cited. There is no public source for Chile's sovereign CDS: they are "
              "commercial data."),
            t("Los mercados globales vienen de quienes los publican: el VIX, de Cboe, que lo calcula. El S&P 500, los "
              "rendimientos de los bonos del Tesoro de Estados Unidos a 2 y 10 años y el índice amplio del dólar de la "
              "Reserva Federal, de FRED, la base de datos del Banco de la Reserva Federal de St. Louis. FRED publica "
              "cada rendimiento el día hábil siguiente, así que los días que aún no tiene vienen de la curva diaria del "
              "Tesoro, que tiene las mismas cifras y las publica hacia las 17:45 de Santiago en verano. La Reserva "
              "Federal publica el índice amplio del dólar los lunes, con los datos hasta el viernes anterior. Después de "
              "su último día, el sitio lo lleva día a día con la fórmula y las ponderaciones de la Reserva Federal (26 "
              "monedas), aplicadas a las paridades diarias del Banco Central, hasta que llegan sus cifras. En 2026, "
              "llevado de viernes a jueves, se apartó en promedio 0,07% del índice de la Reserva Federal. El bitcoin, de "
              "las velas diarias públicas de Coinbase (cierre a medianoche UTC). El cobre es el precio contado oficial "
              "de la Bolsa de Metales de Londres, que la Comisión Chilena del Cobre (Cochilco) publica cada día hábil "
              "hacia las 10:30 en La Rueda y autoriza a reproducir citándola. Antes de 2024, y en el índice de materias "
              "primas, es el precio de referencia diario del Banco Central. El oro y el petróleo, del Banco Central. El "
              "VIX, el S&P 500 y el bitcoin tienen licencia, así que se muestran pero no se publican en el repositorio "
              "ni se ofrecen para descarga. El Banco Central fecha el cobre y el oro por el día hábil en que rigen en su "
              "cuadro de indicadores, que suele ser el siguiente al del mercado, y el sitio no muestra un precio fechado "
              "después del día de hoy en Santiago.",
              "World markets come from their publishers: the VIX from Cboe, which calculates it. The S&P 500, the 2- and "
              "10-year US Treasury yields and the Federal Reserve's broad dollar index from FRED, the St. Louis Fed's "
              "database. FRED posts each yield the next business day, so the days it does not have yet come from the "
              "Treasury's daily yield curve, which has the same figures and posts them by about 17:45 Santiago time in "
              "summer. The Federal Reserve publishes the broad dollar index on Mondays, with data through the Friday "
              "before. After its last day, the site carries it day by day with the Fed's formula and weights (26 "
              "currencies), applied to the Banco Central's daily parities, until the Fed's figures arrive. In 2026, "
              "carried from Friday to Thursday, it was 0.07% away from the Fed's index on average. Bitcoin from "
              "Coinbase's public daily candles (close at midnight UTC). Copper is the London Metal Exchange's official "
              "cash price, which the Comisión Chilena del Cobre (Cochilco) publishes each trading day by about 10:30 "
              "in La Rueda and allows to be reproduced with credit. Before 2024, and in the commodity index, it is the "
              "Banco Central's daily reference price. Gold and oil from the Banco Central. The VIX, the S&P 500 and "
              "bitcoin are licensed, so they are shown but neither published in the repository nor offered for "
              "download. The Banco Central dates copper and gold by the business day they apply in its table of "
              "indicators, usually the one after the market's, and the site shows no price dated after today in "
              "Santiago."),
            t("Comparar países usa las Perspectivas de la economía mundial (World Economic Outlook) del Fondo Monetario "
              "Internacional, que se publican en abril y octubre, leídas de su API DataMapper cada mañana. Son datos "
              "anuales: crecimiento del PIB real, inflación promedio del año, desempleo, balance fiscal y deuda bruta del "
              "gobierno general en % del PIB, cuenta corriente en % del PIB y PIB per cápita en dólares a paridad de poder "
              "de compra. Desde el primer año que el FMI proyecta, la línea va punteada y las tablas marcan el año como "
              "proyección. Los grupos de países (el mundo, las economías avanzadas, las emergentes y en desarrollo, "
              "América Latina y el Caribe y la zona euro) son los del FMI. Las cifras del FMI pueden diferir de las "
              "oficiales de cada país, como las del Banco Central o el INE en el resto del sitio. El FMI permite publicar "
              "sus datos estadísticos citándolo como fuente.",
              "Compare countries uses the International Monetary Fund's World Economic Outlook, published in April and "
              "October, read from its DataMapper API every morning. The data are annual: real GDP growth, average "
              "inflation over the year, unemployment, the general government's fiscal balance and gross debt as % of "
              "GDP, the current account as % of GDP and GDP per capita in purchasing-power-parity dollars. From the first "
              "year the IMF projects, the line is dashed and the tables mark the year as a projection. Country groups "
              "(the world, advanced economies, emerging and developing economies, Latin America and the Caribbean and "
              "the euro area) are the IMF's. The IMF's figures may differ from each country's official ones, such as the "
              "Banco Central's or INE's elsewhere on the site. The IMF allows its statistical data to be published with "
              "the IMF cited as the source."),
            t("Qué movió el peso (Internacional, Monedas) es una estimación del sitio. Las variaciones semanales del "
              "valor del peso en dólares (el dólar observado) se explican con las del índice amplio del dólar de la "
              "Reserva Federal y las del precio del cobre, por mínimos cuadrados en los tres años previos a cada fecha. "
              "La parte de cada factor es su coeficiente por su variación en las últimas 52 semanas, el resto queda como "
              "otros factores, y las partes se reescalan para sumar la variación porcentual del peso. El Banco Central "
              "fecha el dólar observado y el cobre al día hábil siguiente al del mercado, así que el sitio los lleva al "
              "día del mercado antes de compararlos. El diferencial de tasas a dos años con Estados Unidos se probó y "
              "quedó fuera: en casi nueve de cada diez ventanas de tres años su efecto semanal estimado tiene el signo "
              "contrario al esperado, porque las tasas se mueven con el peso más que antes que él.",
              "What moved the peso (International, Currencies) is the site's estimate. Weekly changes in the peso's "
              "value in dollars (the observed rate) are explained by those of the Federal Reserve's broad dollar index "
              "and of the copper price, by least squares over the three years before each date. Each factor's part is "
              "its coefficient times its change over the last 52 weeks, the rest is other factors, and the parts are "
              "rescaled to add up to the peso's percentage change. The Banco Central dates the observed rate and copper "
              "on the business day after the market's, so the site moves them back to the market's day before comparing "
              "them. The two-year rate gap with the United States was tested and left out: in almost nine of every ten "
              "three-year windows its estimated weekly effect has the unexpected sign, because rates move with the "
              "peso rather than ahead of it."),
            t("Todos los datos son públicos. Las transformaciones (tasas anualizadas, promedios, comparaciones) son de "
              "Latido, no de las instituciones que publican los datos.",
              "All the data are public. The transformations (annualized rates, averages, comparisons) are Latido's, "
              "not those of the institutions that publish the data."),
            t("Bajo cada gráfico se pueden descargar sus datos en CSV (fechas AAAA-MM-DD, punto decimal), con toda la "
              "historia que trae el gráfico. Al reutilizarlos, cite la fuente original que indica la nota del gráfico (por "
              "ejemplo, el Banco Central de Chile o el INE) e indique que las transformaciones son de Latido. Los "
              "cierres diarios del IPSA no se ofrecen para descarga. También se puede descargar el gráfico como imagen "
              "(PNG), copiarlo o copiar un enlace que lleva directo a él. La imagen muestra la vista y el período elegidos, "
              "con el título, la leyenda y la dirección del sitio.",
              "Under each chart its data can be downloaded as CSV (YYYY-MM-DD dates, decimal point), with the whole history "
              "the chart carries. When reusing them, cite the original source given in the chart's note (for example the Banco "
              "Central de Chile or INE) and say that the transformations are Latido's. The IPSA's daily closes are not "
              "offered for download. Each chart can also be downloaded as an image (PNG), copied, or shared with a link "
              "that goes straight to it. The image shows the view and period chosen, with the title, the legend and the "
              "site's address."),
        ]),
        Topic("actualizacion", t("Actualización y archivo", "Updates and archive"), [
            t("Un proceso automático consulta las fuentes cada día a las 5:45 y a las 19:45, hora de Santiago, y vuelve a "
              "generar el sitio cuando hay datos nuevos. Los días hábiles también consulta a las 9:15 y a las 11:15, solo si "
              "a esa hora, según el calendario, ya salió una publicación del día que actualiza el sitio. Varias cifras del "
              "INE llegan al sitio a través de la base de datos del Banco Central, que las carga después de que el INE las "
              "publica: la consulta de las 11:15 está pensada para ellas. GitHub, donde corre, agrega tres consultas "
              "programadas (12:17, 14:47 y 00:17 UTC) que a veces se atrasan varias horas. Cada respuesta se guarda tal "
              "como llegó antes de transformarla, para poder evaluar después las primeras cifras y sus revisiones.",
              "An automated job queries the sources every day at 5:45 and 19:45 Santiago time and rebuilds the site when "
              "there is new data. On weekdays it also runs at 9:15 and 11:15, but only when the calendar shows that a "
              "release updating the site has come out that day by then. Several of INE's figures reach the site through "
              "the Banco Central's database, which loads them after INE publishes them: the 11:15 run is meant for them. "
              "GitHub, where it runs, adds three scheduled runs of its own (12:17, 14:47 and 00:17 UTC), which sometimes "
              "come several hours late. Every response is stored as it arrived before it is transformed, so first prints "
              "and their revisions can be scored later."),
        ]),
        Topic("medidas", t("Cómo se calcula", "How it is computed"), [
            t("Variación en 12 meses: frente al mismo período del año anterior. Ritmo anualizado de 3 meses: la variación de "
              "tres meses de una serie desestacionalizada, elevada a un año ((x/x₋₃)⁴ − 1). Las series desestacionalizadas son "
              "las del Banco Central y del INE, salvo el IPC, que ninguno publica desestacionalizado en la BDE: para su ritmo "
              "reciente el sitio lo ajusta por su cuenta (ver «Ritmo reciente de la inflación»).",
              "12-month change: against the same period a year earlier. 3-month annualized pace: the three-month change of a "
              "seasonally adjusted series, compounded to a year ((x/x₋₃)⁴ − 1). Seasonally adjusted series are the Banco "
              "Central's and INE's, except the CPI, which neither publishes seasonally adjusted in the BDE: for its recent pace "
              "the site adjusts it itself (see \"Inflation's recent pace\")."),
            t("Nivel o variación: algunos gráficos tienen dos botones para pasar del nivel a la variación en 12 meses y "
              "viceversa. Los tienen los gráficos de una magnitud cuyo ritmo de crecimiento importa por sí mismo: volúmenes de "
              "producción (Imacec, productividad), valores y volúmenes del comercio, precios de bienes y activos (vivienda, "
              "cobre, dólar, IPSA) y cantidades de personas o viviendas (cotizantes, solicitudes del seguro de cesantía, "
              "deudores, permisos). No los tienen las tasas, participaciones, razones y saldos (desocupación, % del PIB, "
              "diferenciales), los índices que se leen como nivel (confianza en torno a 50, estrés, incertidumbre), las series "
              "que cambian de signo, ni los gráficos cuyo panel ya muestra la variación. La variación compara cada dato con el "
              "del mismo mes, trimestre o día un año antes (el último día hábil anterior, a lo más una semana). Si falta ese "
              "dato, no se calcula. Cada vista tiene su propia tabla y su propio archivo de datos.",
              "Level or change: some charts have two buttons to switch between the level and the 12-month change. Charts get "
              "them when they show a quantity whose growth rate matters on its own: output volumes (IMACEC, productivity), trade "
              "values and volumes, prices of goods and assets (housing, copper, the dollar, the IPSA) and counts of people or "
              "homes (contributors, unemployment-insurance claims, debtors, permits). Rates, shares, ratios and balances "
              "(unemployment, % of GDP, spreads), indices read as levels (confidence around 50, stress, uncertainty), series "
              "that change sign and charts whose panel already shows the change do not. The change compares each figure with "
              "the one for the same month, quarter or day a year earlier (the last trading day before it, at most a week). "
              "When that figure is missing, no change is computed. Each view has its own table and data file."),
            t("Período: los gráficos traen la historia desde 1990, o desde que existe la serie, y se abren mostrando al menos "
              "diez años (cinco en los de barras y en los diarios, tres en los de aportes apilados). La barra bajo cada gráfico, como la de FRED, cambia el "
              "período: se arrastran sus extremos o la ventana completa, un clic fuera de la ventana la lleva ahí, y los "
              "botones muestran el último año, los últimos cinco, diez o toda la historia. El eje vertical se ajusta a lo que "
              "se ve. Los gráficos diarios usan promedios mensuales antes de los últimos seis años, para que la página no pese "
              "demasiado. Los datos descargables son los diarios. La tabla de datos lista los períodos más recientes.",
              "Period: charts carry their history from 1990, or from when the series begins, and open on at least ten years "
              "(five for bar charts and daily ones, three for stacked contributions). The bar under each chart, like FRED's, changes the period: drag its ends "
              "or the whole window, click outside the window to move it there, and the buttons show the last year, the last "
              "five or ten, or all of it. The vertical axis fits what is shown. Daily charts use monthly averages before the "
              "last six years, to keep the page light. The downloadable data are the daily ones. The data table lists the "
              "most recent periods."),
            t("Buscador: el cuadro de búsqueda (o la tecla /) encuentra un indicador en cualquier página por su nombre en "
              "español o en inglés, sin importar tildes ni mayúsculas, con algunos sinónimos (desempleo encuentra desocupación y "
              "dólar encuentra tipo de cambio), y lleva al gráfico, panel, tabla o cifra que lo muestra.",
              "Search: the search box (or the / key) finds an indicator on any page by its name in Spanish or English, "
              "ignoring accents and case, with some synonyms (unemployment finds desocupación and dollar finds tipo de cambio), and "
              "takes you to the chart, panel, table or figure that shows it."),
            t("Trayectoria de la TPM implícita en swaps: tasas promedio entre plazos sucesivos de los swaps promedio cámara "
              "(90 y 180 días, 1 y 2 años), con interés simple. Incluyen premios por plazo, así que son una guía, no un pronóstico.",
              "Swap-implied policy path: average rates between successive tenors of the overnight index swaps (90 and 180 "
              "days, 1 and 2 years), with simple interest. They include term premia, so they are a guide, not a forecast."),
            t("Compensación inflacionaria: tasa en pesos menos tasa en UF del mismo plazo (swaps a 2 años, bonos a 10). Incluye "
              "premios y el rezago de la UF frente al IPC.",
              "Inflation compensation: the peso yield minus the UF yield of the same maturity (2-year swaps, 10-year bonds). "
              "It includes premia and the UF's lag behind the CPI."),
            t("Tasas largas (Mercados): la tasa en pesos a 10 años (BCP/BTP) se reparte en la tasa en UF del mismo plazo "
              "(BCU/BTU), que es real, y la compensación inflacionaria, la diferencia entre ambas, solo con los días en que "
              "se transaron los dos bonos. La comparación con Estados Unidos le resta el rendimiento del bono del Tesoro "
              "a 10 años (FRED). Los cambios en un año usan el último día con las tres tasas y el último día así un año "
              "antes, de modo que las partes suman exacto.",
              "Long rates (Markets): the 10-year yield in pesos (BCP/BTP) is split into the UF yield of the same maturity "
              "(BCU/BTU), which is real, and inflation compensation, the difference between the two, using only days on "
              "which both bonds traded. The comparison with the United States subtracts the 10-year Treasury yield "
              "(FRED). Changes over a year use the last day with all three yields and the last such day a year earlier, "
              "so the parts add up exactly."),
            t("Salarios reales: el índice de remuneraciones del INE dividido por su IPC, en variación de 12 meses. Ventas "
              "minoristas (IVDCM): promedio de 28 días frente a los mismos 28 días 52 semanas antes, para comparar los mismos "
              "días de la semana.",
              "Real wages: INE's wage index divided by its CPI, as a 12-month change. Retail sales (IVDCM): the 28-day average "
              "against the same 28 days 52 weeks earlier, so the same weekdays are compared."),
            t("Ciclos de la TPM: seguidillas de movimientos en la misma dirección, según la tasa vigente cada día. En "
              "Internacional, el mismo criterio ubica a cada banco central en su ciclo: cuánto ha movido su tasa desde el "
              "primer movimiento del último ciclo, y si la movió en los últimos seis meses o está sin cambios desde entonces. "
              "Zona euro: la tasa de depósito del BCE. Estados Unidos: el límite superior del rango de la Reserva Federal. La "
              "TPM real "
              "resta la inflación que esperan los economistas a 11 meses (EEE de ese mes). Tipo de cambio real: el índice TCR "
              "del Banco Central frente a su promedio de los últimos 20 años. Estrés financiero: el índice de stress local del "
              "Banco Central, la suma de sus componentes de tipo de cambio y tasa soberana. El percentil compara el último día "
              "con todos los días desde 2007.",
              "Policy-rate cycles: runs of moves in the same direction, from the rate in force each day. On Internacional, the "
              "same rule places each central bank in its cycle: how far it has moved its rate since the first move of its latest "
              "cycle, and whether it moved it in the last six months or has left it unchanged since. Euro area: the ECB's "
              "deposit rate. United States: the top of the Federal Reserve's range. The real policy rate "
              "subtracts the inflation economists expect 11 months ahead (that month's EEE). Real exchange rate: the Banco "
              "Central's TCR index against its average of the last 20 years. Financial stress: the Banco Central's local stress "
              "index, the sum of its exchange-rate and sovereign-rate components. The percentile compares the latest day with "
              "every day since 2007."),
            t("Confianza: el IMCE (ICARE y Universidad Adolfo Ibáñez) y el IPEC (GfK Adimark) son índices de difusión entre 0 "
              "y 100. Sobre 50 predominan las respuestas optimistas. Materias primas: precios en dólares del cobre (Bolsa de "
              f"Metales de Londres), el litio y el petróleo WTI, como índices (promedio de {BASE_YEAR} = 100).",
              "Confidence: the IMCE (ICARE and Universidad Adolfo Ibáñez) and the IPEC (GfK Adimark) are diffusion indices "
              "from 0 to 100. Above 50, optimistic answers dominate. Commodities: dollar prices of copper (London Metal "
              f"Exchange), lithium and WTI oil, as indices ({BASE_YEAR} average = 100)."),
            t("Monedas: el Banco Central publica cada moneda en unidades por dólar (para el peso chileno, el dólar "
              "observado). El sitio usa su inverso, el valor en dólares, para que un alza sea una moneda más fuerte. El cambio "
              "en 12 meses compara la última cotización con la del mismo día un año antes, o la anterior más cercana.",
              "Currencies: the Banco Central publishes each currency in units per dollar (for the Chilean peso, the observed "
              "dollar). The site uses the inverse, the value in dollars, so that a rise is a stronger currency. The 12-month "
              "change compares the latest quote with the one on the same day a year earlier, or the closest one before it."),
            t("Ingreso nacional (Actividad): el ingreso nacional bruto disponible real del Banco Central (serie empalmada, "
              "referencia 2018) junto al PIB, ambos sin desestacionalizar, cada trimestre frente al mismo trimestre del año "
              "anterior. El ingreso parte del PIB y le agrega el efecto de los términos de intercambio, las rentas netas con "
              "el exterior y las transferencias. El nivel compara sumas de cuatro trimestres con las de 2019.",
              "National income (Activity): the Banco Central's real gross national disposable income (spliced series, 2018 "
              "reference) beside GDP, both unadjusted, each quarter against the same quarter a year earlier. Income starts "
              "from GDP and adds the effect of the terms of trade, net income from abroad and transfers. The level compares "
              "sums of four quarters with those of 2019."),
            t("Frente a la tendencia (Actividad): para cada serie se ajusta una recta al logaritmo en los cinco años hasta "
              "septiembre de 2019 (series mensuales) o el tercer trimestre de 2019 (trimestrales), antes del estallido social "
              "y de la pandemia, y se prolonga hasta hoy. La distancia es 100 × (observado / tendencia − 1). Las series sin "
              "desestacionalizar se suavizan antes: el ingreso nacional en sumas de cuatro trimestres, el PIB por hora en "
              "promedios de cuatro trimestres y las remuneraciones reales en promedios de 12 meses. Un nivel de precios sobre "
              "su tendencia es una brecha acumulada, no una tasa de inflación.",
              "Against the trend (Activity): for each series a straight line is fitted to its logarithm over the five years to "
              "September 2019 (monthly series) or the third quarter of 2019 (quarterly), before the social unrest and the "
              "pandemic, and carried forward to today. The gap is 100 × (actual / trend − 1). Unadjusted series are smoothed "
              "first: national income as sums of four quarters, GDP per hour as averages of four quarters and real wages as "
              "12-month averages. A price level above its trend is a cumulative gap, not an inflation rate."),
            t("Recesiones anteriores (Actividad): a falta de un fechado oficial de los ciclos en Chile, una recesión es aquí "
              "dos o más trimestres seguidos de caída del PIB desestacionalizado, y su máximo es el trimestre anterior a la "
              "primera caída. Se comparan las que cayeron al menos 2% desde el máximo en los tres años siguientes (1998, 2008 "
              "y 2019, que incluye la caída del segundo trimestre de 2020). El episodio actual parte en el mayor PIB de los "
              "últimos ocho trimestres. Las cuentas nacionales, el IPSA y las colocaciones reales se miden como índice "
              "(máximo = 100), la desocupación como cambio en puntos, y el empleo y los salarios reales en variación en 12 "
              "meses, como vienen las series históricas del INE. La desocupación histórica se desestacionaliza con el mismo "
              "método STL que el IPC, aplicado a la tasa.",
              "Past recessions (Activity): Chile has no official dating of its cycles, so a recession is here two or more "
              "quarters in a row of falling seasonally adjusted GDP, and its peak is the quarter before the first fall. "
              "Compared are those whose GDP fell at least 2% below the peak within three years (1998, 2008 and 2019, which "
              "takes in the fall of the second quarter of 2020). The current episode starts at the highest GDP of the last "
              "eight quarters. National accounts, the IPSA and real loans are measured as an index (peak = 100), "
              "unemployment as a change in points, and employment and real wages as 12-month changes, as INE's historical "
              "series come. Historical unemployment is seasonally adjusted with the same STL method as the CPI, applied to "
              "the rate."),
            t("Holgura (Empleo): cuatro indicadores en una misma escala, cada uno medido como el número de desviaciones "
              "estándar que lo separan de su promedio de los doce meses a septiembre de 2019. La desviación estándar es la de "
              "sus valores mensuales desde 2010 (2017 para los avisos), sin marzo de 2020 a diciembre de 2021. La desocupación "
              "y la subutilización van invertidas, así que positivo significa siempre menos holgura. La tasa de ocupación de "
              "25 a 54 años y la SU4 se desestacionalizan con el método STL.",
              "Slack (Jobs): four gauges on one scale, each measured as the number of standard deviations from its average of "
              "the twelve months to September 2019. The standard deviation is that of its monthly values since 2010 (2017 for "
              "job ads), leaving out March 2020 to December 2021. Unemployment and underutilization are flipped, so positive "
              "always means less slack. The employment rate of 25 to 54 year olds and SU4 are seasonally adjusted with STL."),
            t("Monitor de riesgos (Riesgos): cada indicador se ubica en su propia historia por su percentil, la proporción de "
              "meses o trimestres con un valor igual o menos riesgoso que el último. El sentido se fija para que un percentil "
              "alto sea siempre más riesgo: más deuda, morosidad, estrés, spread, incertidumbre o intereses, una curva más "
              "plana, una caída mayor del IPSA, estándares de crédito más restrictivos, una cuenta corriente, una posición de "
              "inversión o un balance fiscal más bajos. El punto es el mismo indicador un año antes, frente a la misma "
              "historia. El percentil usa toda la historia de cada serie, también la posterior a cada fecha. El promedio en el "
              "tiempo toma los indicadores con al menos diez años de historia, promedia cada área y luego las áreas, y un dato "
              "trimestral se mantiene hasta seis meses después de su trimestre, a la espera del siguiente.",
              "Risk monitor (Risks): each indicator is placed in its own history by its percentile, the share of months or "
              "quarters with a value as risky as the latest or less. The sign is set so that a high percentile always means "
              "more risk: more debt, delinquency, stress, spread, uncertainty or interest, a flatter curve, a deeper fall in "
              "the IPSA, tighter lending standards, a lower current account, investment position or fiscal balance. The dot is "
              "the same indicator a year earlier, against the same history. The percentile uses each series' whole history, "
              "including what came after each date. The average over time takes the indicators with at least ten years of "
              "history, averages each area and then the areas, and a quarterly figure stands for up to six months after its "
              "quarter, waiting for the next."),
            t("Señales de recesión (Riesgos): siete reglas, cada una con su historial frente a los episodios de dos o más "
              "trimestres seguidos de caída del PIB desestacionalizado desde 1996 (la regla de Recesiones anteriores): la curva "
              "invertida (10 menos 2 años bajo cero, promedio del mes), la desocupación desestacionalizada 0,5 puntos sobre su "
              "mínimo de los 12 meses anteriores (regla de Sahm), el IPSA real 20% bajo su máximo de 12 meses, el cobre 20% más "
              "barato que un año antes, el IMCE bajo 50, el IPEC 10 puntos bajo el de un año antes y el spread EMBIG de Chile "
              "100 pb sobre el de un año antes. Una señal avisó si estuvo encendida algún mes de los cuatro trimestres previos "
              "al máximo o del trimestre del máximo. Llegó tarde si se encendió en los cuatro trimestres siguientes. Cada "
              "encendido sin un máximo cuatro trimestres antes o después es una falsa alarma, salvo los del último año, que aún "
              "no se juzgan.",
              "Recession signals (Risks): seven rules, each with its record against the episodes of two or more quarters in a "
              "row of falling seasonally adjusted GDP since 1996 (the rule of Past recessions): the inverted curve (10 minus 2 "
              "years below zero, monthly average), seasonally adjusted unemployment 0.5 points above its low of the previous 12 "
              "months (Sahm's rule), the real IPSA 20% below its 12-month high, copper 20% cheaper than a year earlier, the IMCE "
              "below 50, the IPEC 10 points below a year earlier and Chile's EMBIG spread 100 bp above a year earlier. A signal "
              "warned if it was on in some month of the four quarters before the peak or of the peak's quarter. It came late if "
              "it turned on in the four quarters after. Each turn with no peak within four quarters either side is a false "
              "alarm, except those of the last year, which are not judged yet."),
            t("Varias medidas propias adaptan las de Econvitals: la inflación de fondo (su medida «ecuménica»), el costo "
              "laboral unitario de tendencia, los indicadores compuestos, los avisos laborales por desocupado, las tasas "
              "ajustadas por edad, la distancia a la tendencia, la comparación con recesiones anteriores, la holgura del "
              "mercado laboral y el monitor de riesgos.",
              "Several house measures adapt Econvitals' own: underlying inflation (its \"ecumenical\" measure), trend unit "
              "labor costs, the composite indicators, job ads per unemployed person, the age-adjusted rates, the gap to the "
              "trend, the comparison with past recessions, labor market slack and the risk monitor."),
        ]),
        Topic("aportes", t("Aportes", "Contributions"), [
            t("Los gráficos de aportes apilan, en cada período, lo que cada parte sumó o restó a la variación del total: las "
              "partes que suben se apilan desde cero hacia arriba, las que bajan hacia abajo, y la línea oscura es la variación "
              "del total, que es la suma de las barras. Hasta cuatro partes tienen color propio. Si hay más, la quinta (o la "
              "suma de las que sobran) va en gris.",
              "Contribution charts stack, for each period, what each part added to or took from the total's change: parts "
              "that rise stack up from zero, parts that fall stack down, and the dark line is the total's change, which is "
              "the sum of the bars. Up to four parts have their own color. With more, the fifth (or the sum of the rest) is "
              "gray."),
            t("PIB por componente del gasto e Imacec por sector: contribuciones que publica el Banco Central (series "
              "originales, referencia 2018, desde 2014). El Banco Central publica el aporte de las importaciones con el signo de "
              "su crecimiento. Como el PIB las resta, las exportaciones netas son el aporte de las exportaciones menos el de las "
              "importaciones. Exportaciones e importaciones por sector: el cambio de cada sector en los últimos tres meses "
              "frente a los mismos de un año antes, dividido por el total de esos meses un año antes. Ocupados por categoría: "
              "el cambio en 12 meses de cada categoría de la Encuesta Nacional de Empleo, en miles de personas.",
              "GDP by expenditure component and IMACEC by sector: contributions the Banco Central publishes (original series, "
              "2018 reference, since 2014). The Banco Central publishes the imports' contribution with the sign of their "
              "growth. Since GDP subtracts them, net exports are the exports' contribution minus the imports'. Exports and "
              "imports by sector: each sector's change over the last three months against the same months a year earlier, "
              "divided by the total for those months a year earlier. Employment by category: each category's 12-month "
              "change in the employment survey, in thousands of people."),
            t("Componentes del IPC (bienes y servicios sin volátiles, alimentos volátiles, energía y resto de volátiles): "
              "con el empalme de la canasta 2023 del Banco Central. Mientras dura una canasta del INE, el IPC es un índice de "
              "pesos fijos, así que el índice general es una combinación fija de los índices de los componentes. Sus "
              "coeficientes (los pesos de la canasta, escalados por el empalme) se estiman por mínimos cuadrados con los meses "
              "de cada canasta y el diciembre anterior, cuando la nueva canasta parte del nivel de la anterior. El aporte de un "
              "componente es su coeficiente por el cambio de su índice, dividido por el IPC de un año antes. Cuando entre los "
              f"dos meses hubo cambio de canasta, la canasta antigua cubre el tramo hasta diciembre y la nueva el resto.{fit_es}",
              "CPI components (goods and services without volatile items, volatile food, energy and the other volatile "
              "items): with the Banco Central's 2023-basket splice. While an INE basket lasts, the CPI is a fixed-weight "
              "index, so the headline is a fixed combination of the component indices. Its coefficients (the basket's "
              "weights, scaled by the splice) are estimated by least squares over each basket's months and the December "
              "before them, when the new basket starts at the old one's level. A component's contribution is its coefficient "
              "times the change in its index, divided by the CPI a year earlier. When a basket changed between the two "
              f"months, the old basket covers the stretch up to December and the new one the rest.{fit_en}"),
            t("El IPC de base 2023 es un índice de canasta fija: el índice general es el promedio de los índices de las 13 "
              "divisiones ponderado por su peso en la canasta. El aporte de una división a la variación en 12 meses es su peso "
              "por el cambio de su índice, dividido por el índice general de hace un año. Los aportes suman la variación en 12 "
              f"meses del IPC{check_es}.",
              "The 2023-base CPI is a fixed-basket index: the headline is the average of the 13 division indices weighted by "
              "their basket shares. A division's contribution to the 12-month change is its weight times the change in its "
              f"index, divided by the headline index a year earlier. The contributions add up to the CPI's 12-month change{check_en}."),
        ]),
        Topic("ritmo", t("Ritmo reciente de la inflación", "Inflation's recent pace"), [
            t("Ni el INE ni el Banco Central publican un IPC desestacionalizado en la BDE, así que el sitio lo ajusta: STL "
              "(descomposición estacional por LOESS, como la implementa statsmodels) sobre el logaritmo de cada índice desde "
              "2005, con período 12, un suavizador estacional de 23 meses, para que el patrón cambie lento cuando cambia la "
              "canasta, y el ajuste robusto, que deja los saltos aislados fuera del patrón. El ritmo compara los últimos tres "
              "meses ajustados con los tres anteriores, a tasa anual. Las variaciones en 12 meses del índice ajustado quedan "
              "a unas centésimas de las publicadas, la prueba de que el ajuste solo mueve meses dentro del año. Como todo "
              "ajuste estacional, los últimos meses se revisan con cada dato nuevo.",
              "Neither INE nor the Banco Central publishes a seasonally adjusted CPI in the BDE, so the site adjusts it: STL "
              "(seasonal-trend decomposition by LOESS, as statsmodels implements it) on the log of each index since 2005, "
              "with period 12, a 23-month seasonal smoother, so the pattern changes slowly as the basket changes, and the "
              "robust fit, which keeps isolated jumps out of the pattern. The pace compares the last three adjusted months "
              "with the three before, at an annual rate. The adjusted index's 12-month changes stay within a few "
              "hundredths of the published ones, the check that the adjustment only moves months within the year. Like any "
              "seasonal adjustment, the latest months are revised with each new reading."),
            t("Inflación de fondo: la mediana de nueve lecturas, tres medidas (el "
              "IPC y el IPC sin alimentos ni energía del INE, y el IPC sin volátiles del Banco Central) en tres horizontes "
              "(los últimos 3 y 6 meses, desestacionalizados y anualizados, y los últimos 12). Antes, cada medida se corrige "
              "por su diferencia promedio con el IPC en 2010–2019, para que todas estimen la tendencia del IPC.",
              "Underlying inflation: the median of nine readings, three measures "
              "(INE's CPI and CPI excluding food and energy, and the Banco Central's CPI excluding volatile items) at three "
              "horizons (the last 3 and 6 months, seasonally adjusted and annualized, and the last 12). First, each measure "
              "is corrected by its average gap to the CPI in 2010-2019, so that all estimate the CPI's trend."),
        ]),
        Topic("costos", t("Costo laboral unitario de tendencia", "Trend unit labor costs"), [
            t("El crecimiento de los salarios menos el de la productividad de tendencia. Salarios: el "
              "promedio de las variaciones en 12 meses del índice de remuneraciones (IR) y del índice de costos laborales "
              "(ICL) del INE. Productividad de tendencia: la tasa anual a la que creció el PIB por hora trabajada entre los "
              "promedios de 2010 y 2019, la década antes de la pandemia (PIB trimestral sobre las horas efectivas de la "
              "Encuesta Nacional de Empleo). Con una participación del trabajo estable, un costo laboral unitario que crece "
              "3% al año es coherente con la meta de inflación. Por eso el gráfico marca 3%, como referencia.",
              "Wage growth less trend productivity growth. Wages: the average of the 12-month changes of "
              "INE's wage index (IR) and labor cost index (ICL). Trend productivity: the annual rate at which GDP per hour "
              "worked grew between its 2010 and 2019 averages, the decade before the pandemic (quarterly GDP over the "
              "employment survey's actual hours). With a steady labor share, unit labor costs growing 3% a year are "
              "consistent with the inflation target. That is why the chart marks 3%, as a reference."),
        ]),
        Topic("compuestos", t("Indicadores compuestos", "Composite indicators"), [
            t(f"Cada serie se estandariza frente a su propia historia desde enero de 2013 (o toda su historia, si es más "
              f"corta): {equation(f, signed=True)}, donde x es el dato del mes, la mediana y la desviación absoluta mediana "
              "(DAM) son las de esa historia, y s vale 1, o −1 cuando un dato más alto significa menos actividad (el cambio "
              f"de la desocupación). Con datos normales, {scale} × DAM es igual a la desviación estándar, pero meses "
              "extremos como los de 2020 no la agrandan. El puntaje tiene un tope de ±4. El indicador de cada tema es el "
              "promedio de los puntajes de sus series: cero es un mes típico desde 2013, y 1 significa que, en promedio, "
              "las series están una desviación estándar sobre lo típico. La mediana y la DAM usan toda la historia, así que "
              "los puntajes pasados cambian un poco con cada dato nuevo. Un mes necesita el 60% de las series con dato "
              "propio, y una serie que se publica más tarde repite su último dato hasta dos meses. La portada muestra los "
              "dos indicadores juntos desde 2013.",
              f"Each series is standardized against its own history since January 2013 (or all of it, if shorter): "
              f"{equation(f, signed=True)}, where x is the month's reading, the median and the median absolute deviation "
              "(MAD) are those of that history, and s is 1, or −1 when a higher reading means less activity (the change in "
              f"unemployment). For normal data, {scale} × MAD equals the standard deviation, but extreme months such as "
              "2020's do not inflate it. Scores are capped at ±4. Each theme's indicator is the average of its series' "
              "scores: zero is a typical month since 2013, and 1 means that the series stand, on average, one standard "
              "deviation above typical. The median and the MAD use the whole history, so past scores shift a little with "
              "each new reading. A month needs 60% of the series with their own reading, and a series published later "
              "repeats its latest reading for up to two months. The front page shows both indicators together since 2013."),
            t("Actividad: " + listing([lower_first(c.es) for c in ACTIVITY_SERIES], "y") + ". Inflación: "
              + listing([lower_first(c.es) for c in INFLATION_SERIES], "y") + ". La expectativa a 23 meses de la EEE "
              "queda fuera: casi siempre está en 3%, así que su desviación absoluta mediana es cero. No hay una versión que "
              "mida cada serie frente a su pronóstico: en Chile las encuestas solo cubren el IPC y el Imacec (ver "
              "Sorpresas).",
              "Activity: " + listing([lower_first(c.en) for c in ACTIVITY_SERIES], "and") + ". Inflation: "
              + listing([lower_first(c.en) for c in INFLATION_SERIES], "and") + ". The EEE's 23-month expectation is "
              "left out: it sits at 3% nearly every month, so its median absolute deviation is zero. There is no version "
              "that measures each series against its forecast: in Chile the surveys only cover the CPI and the IMACEC (see "
              "Surprises)."),
        ]),
        Topic("condiciones-financieras", t("Condiciones financieras", "Financial conditions"), [
            t("El índice de condiciones financieras (Mercados) resume doce indicadores en cuatro canales: política "
              "monetaria, crédito bancario, mercados locales y condiciones externas. Los indicadores se eligieron entre unos "
              "cincuenta candidatos con reglas que no miran la actividad: un signo claro (un alza estrecha las condiciones), "
              "sin tendencia de largo plazo (una tendencia lineal que explique 40% o más de su varianza se leería como "
              "décadas de condiciones cada vez más holgadas o estrechas), que se mueva con los demás indicadores de su "
              "canal (correlación promedio de al menos 0,15), una sola medida por fuente y ningún índice que ya contenga a "
              "otros. Así quedaron fuera, por ejemplo, el spread de los créditos de consumo (cae durante décadas), el "
              "spread on-shore del dólar y el de los créditos comerciales (no se mueven con su canal) y "
              "el índice de estrés local del Banco Central (un compuesto de indicadores que ya están). El VIX y el índice "
              "de condiciones financieras de la Reserva Federal de Chicago, comunes en estos índices, no son de dominio "
              "público: los "
              "reemplazan la prima de riesgo de los bonos de empresas de Estados Unidos (excess bond premium) de la Junta "
              "de la Reserva Federal y el índice de estrés financiero de la Office of Financial Research, ambos de dominio "
              "público.",
              "The financial conditions index (Markets) sums up twelve indicators in four channels: monetary policy, bank "
              "credit, local markets and external conditions. They were chosen from about fifty candidates by rules that do "
              "not look at activity: a clear sign (a rise tightens conditions), no long-run trend (a linear trend "
              "explaining 40% or more of the variance would read as decades of ever looser or tighter conditions), moving "
              "with the other indicators of its channel (an average correlation of at least 0.15), one measure per source "
              "and no index that already contains others. That left out, for example, the consumer loan spread (it falls "
              "over decades), the onshore dollar spread and the commercial loan spread (they do not move "
              "with their channel) and the Banco Central's local stress index (a composite of indicators already in). The "
              "VIX and the Chicago Fed's financial conditions index, common in such indices, are not in the public domain: "
              "in their place "
              "are the Federal Reserve Board's excess bond premium and the Office of Financial Research's financial "
              "stress index, both in the public domain."),
            t("En diciembre de 2026 pasaron por las mismas reglas las variables de los índices de la Reserva Federal "
              "(Chicago, Kansas City, St. Louis, Cleveland y la Junta) y del FMI que tienen una contraparte pública en "
              "Chile. Entró la diferencia entre el bono en pesos a 5 años y el del Tesoro de Estados Unidos, que usa el "
              "FMI. Quedaron fuera los spreads interbancarios y de depósitos (el Banco Central ancla la tasa "
              "interbancaria a la TPM, y no se mueven con ningún canal), la morosidad de los créditos bancarios (sigue al "
              "ciclo con rezago), los spreads de la encuesta de crédito (dicen lo mismo que sus estándares), la "
              "volatilidad del BCU a 10 años (esa serie ya es la tasa real larga del índice) y los precios de vivienda "
              "(llegan con dos trimestres de rezago). Chile no tiene una fuente pública con historia larga de spreads de "
              "bonos de empresas ni de volatilidad de las acciones, dos piezas habituales de esos índices.",
              "In December 2026 the variables of the Federal Reserve's indices (Chicago, Kansas City, St. Louis, Cleveland "
              "and the Board) and of the IMF's that have a public Chilean counterpart went through the same rules. The gap "
              "between the 5-year peso bond and the US Treasury, which the IMF uses, came in. Left out: interbank and "
              "deposit spreads (the Banco Central pins the interbank rate to the TPM, and they move with no channel), "
              "bank loan delinquency (it follows the cycle with a lag), the lending survey's spreads (they say what its "
              "standards say), the 10-year BCU's volatility (that series is already the index's long real rate) and "
              "house prices (two quarters late). Chile has no public source with a long history of corporate bond spreads "
              "or of equity volatility, two usual parts of those indices."),
            t("Pesos: cada indicador pesa lo mismo dentro de su canal y los cuatro canales pesan lo mismo en el índice. "
              "Los pesos se pueden estimar de dos maneras, y ninguna funciona bien con los datos de Chile. Los modelos de "
              "factores, como los de la Reserva Federal de Chicago, Kansas City y St. Louis o el del FMI, pesan cada "
              "indicador según cuánto se mueve con los demás, y en Chile lo que se mueve junto es el estrés de los "
              "mercados: un factor estimado por máxima verosimilitud da 5% del peso a la política monetaria y 33% al "
              "EMBIG solo. Sus pesos cambian además al llegar datos nuevos (el canal externo pasa de 61% con datos hasta "
              "2011 a 26% con datos hasta 2026), lo que reescribe la historia del índice. Los pesos según el efecto en "
              "la actividad, como los del índice FCI-G de la Junta de la Reserva Federal, que los saca de su modelo "
              "FRB/US, tendrían que estimarse con los mismos datos: el canal externo sale con el signo contrario (más "
              "estrechez, más crecimiento) y el peso del crédito va de 12% a 49% según el año en que termina la muestra. "
              "Canales de igual peso, además, no dependen de cuántas series públicas tenga cada canal. Un índice de "
              "componentes principales con el mismo ruido en cada indicador, cuyos pesos sí son estables, tiene una "
              "correlación de 0,98 con este. Un modelo de factores con pesos que cambian en el tiempo (Koop y Korobilis, "
              "2014) da casi el mismo índice (correlación de 0,95), pero baja el peso de un indicador cuando se aparta de "
              "los demás, justo cuando trae información: la política monetaria tuvo 29% del peso en diciembre de 2008 y "
              "3% en noviembre de 2022, con la TPM en 11,25%.",
              "Weights: each indicator weighs the same within its channel and the four channels weigh the same in the "
              "index. Weights can be estimated in two ways, and neither works well with Chile's data. Factor models, like "
              "the Chicago, Kansas City and St. Louis Feds' or the IMF's, weigh each indicator by how much it moves with "
              "the rest, and in Chile what moves together is market stress: a factor estimated by maximum likelihood "
              "gives monetary policy 5% of the weight and the EMBIG alone 33%. Its weights also move as data arrive (the "
              "external channel goes from 61% with data to 2011 to 26% with data to 2026), which rewrites the index's "
              "past. Weights by the effect on activity, like those of the Federal Reserve Board's FCI-G, which takes them "
              "from its FRB/US model, would have to be estimated from the same data: the external channel gets the wrong "
              "sign (tighter, more growth) and credit's weight goes from 12% to 49% depending on the year the sample "
              "ends. Equal channels also do not depend on how many public series each channel has. A principal-components "
              "index with the same noise in every indicator, whose weights are stable, correlates 0.98 with this one. A "
              "factor model with time-varying weights (Koop and Korobilis, 2014) gives nearly the same index (a "
              "correlation of 0.95), but it cuts an indicator's weight when it breaks from the others, just when it "
              "carries news: monetary policy had 29% of the weight in December 2008 and 3% in November 2022, with the TPM "
              "at 11.25%."),
            t("Frente al FMI (diciembre de 2026): el FMI publicó un índice para Chile en su Global Financial Stability "
              "Report de abril de 2017 (gráfico 3.2), de enero de 1999 a junio de 2016: un modelo de factores con "
              "parámetros que cambian en el tiempo sobre diez tipos de indicadores, al que se le quita lo que explican la "
              "producción industrial y la inflación. Su correlación con este índice es 0,88 en niveles y 0,87 en sus "
              "cambios en 12 meses. Un factor sobre estos mismos doce indicadores se le parece más (0,95), porque ambos "
              "pesan lo que se mueve junto: la diferencia está sobre todo en la política monetaria, que el diseño del FMI "
              "deja fuera. Es la segunda vista del gráfico del índice.",
              "Against the IMF (December 2026): the IMF published an index for Chile in its April 2017 Global Financial "
              "Stability Report (Figure 3.2), from January 1999 to June 2016: a factor model with time-varying parameters "
              "on ten kinds of indicators, with what industrial production and inflation explain taken out. It "
              "correlates 0.88 with this index in levels and 0.87 in 12-month changes. A factor on these same twelve "
              "indicators is closer to it (0.95), because both weigh what moves together: the difference is mostly "
              "monetary policy, which the IMF's design leaves out. It is the index chart's second view."),
            t("Prueba frente a la actividad (diciembre de 2026): cada mes desde 2006, el índice se recalculó solo con los "
              "datos publicados hasta entonces y se usó para pronosticar el crecimiento anualizado del Imacec no minero "
              "desestacionalizado en los 3, 6 y 12 meses siguientes, frente a un pronóstico con solo el crecimiento "
              "reciente. Sin los meses de la pandemia, el error cuadrático medio bajó 8%, 11% y 17% (test de Clark y West, "
              "p bajo 0,01), y para el Imacec total, 5%, 9% y 15%. La mejora se concentra entre 2006 y 2015, con la "
              "crisis financiera global. Entre 2016 y 2026 mejora algo a 3 meses (2%) y no mejora a 6 ni a 12 meses. "
              "Tampoco mejora de forma confiable el pronóstico del décimo percentil del crecimiento. Un índice de "
              "componentes principales con nueve indicadores del tipo habitual mejoró el pronóstico apenas 3% a 3 meses, y "
              "nada a 6 ni a 12, y un factor sobre los doce indicadores de este índice, 4% a cada horizonte. En toda "
              "la muestra, una desviación estándar más estrecha se asocia con un crecimiento anualizado del Imacec no "
              "minero unos 2 puntos menor en los meses siguientes. Los canales de política monetaria y de crédito aportan "
              "casi toda la capacidad de pronóstico. Los de mercados locales y condiciones externas se mantienen porque el "
              "índice mide las condiciones y no es un modelo de pronóstico, y por la misma razón entró el bono en pesos "
              "frente al Tesoro, aunque resta algo de precisión. El detalle, con cada variante probada, está en la "
              "carpeta research/fci del repositorio.",
              "Test against activity (December 2026): each month since 2006, the index was recomputed with only the data "
              "published by then and used to forecast the annualized growth of the seasonally adjusted non-mining IMACEC "
              "over the next 3, 6 and 12 months, against a forecast with recent growth alone. Without the pandemic months, "
              "the root mean squared error fell 8%, 11% and 17% (Clark and West test, p below 0.01), and for the total "
              "IMACEC 5%, 9% and 15%. The gain is concentrated in 2006 to 2015, with the global financial crisis. From "
              "2016 to 2026 it improves a little at 3 months (2%) and not at 6 or 12 months. Nor does it reliably "
              "improve the forecast of growth's 10th percentile. A principal-components index of nine indicators of the "
              "usual kind improved the forecast by just 3% at 3 months, and not at all at 6 or 12, and a factor on this "
              "index's twelve indicators by 4% at each horizon. Over the whole sample, one standard deviation tighter goes "
              "with annualized non-mining IMACEC growth about 2 points lower over the following months. The monetary "
              "policy and credit channels carry nearly all of the forecasting power. Local markets and external "
              "conditions stay because the index measures conditions and is not a forecasting model, and for the same "
              "reason the peso bond against the Treasury came in, though it takes away some precision. The details, with "
              "every variant tried, are in the repository's research/fci folder."),
        ]),
        Topic("reglas-politica", t("Reglas de política", "Policy rules"), [
            t("Cada regla (Mercados, Reglas de política) es TPM neutral + 1,5 × (inflación − 3) + b × brecha de actividad, "
              "con b = 0,5 en la regla de Taylor (1993) y b = 1 en la que pesa más la actividad (Taylor, 1999). La TPM "
              "neutral es la que estimaba el Banco Central en cada momento, el punto medio del rango de cada IPoM que la "
              "revisó: 4,25% desde septiembre de 2016 (rango de 4 a 4,5%), 4% desde junio de 2019 (3,75 a 4,25%), 3,5% "
              "desde junio de 2021 (3,25 a 3,75%), 3,75% desde diciembre de 2022 (3,5 a 4%), 4% desde diciembre de 2023 "
              "(3,5 a 4,5%) y 4,25% desde diciembre de 2025 (3,75 a 4,75%). La inflación es la esperada a 11 meses en la "
              "Encuesta de Expectativas Económicas o el IPC sin volátiles en 12 meses, y la meta es 3%.",
              "Each rule (Markets, Policy rules) is neutral TPM + 1.5 × (inflation − 3) + b × activity gap, with b = 0.5 "
              "in Taylor's (1993) rule and b = 1 in the one weighing activity more (Taylor, 1999). The neutral TPM is the "
              "one the Banco Central estimated at each time, the midpoint of the range of each IPoM that revised it: 4.25% "
              "from September 2016 (a 4 to 4.5% range), 4% from June 2019 (3.75 to 4.25%), 3.5% from June 2021 (3.25 to "
              "3.75%), 3.75% from December 2022 (3.5 to 4%), 4% from December 2023 (3.5 to 4.5%) and 4.25% from December "
              "2025 (3.75 to 4.75%). Inflation is the one expected 11 months ahead in the Economic Expectations Survey or "
              "the CPI excluding volatile items over 12 months, and the target is 3%."),
            t("La brecha es la distancia, en %, entre el Imacec no minero desestacionalizado y su tendencia de "
              "Hodrick-Prescott (λ = 129.600, el valor habitual para datos mensuales). El filtro se corre cada mes solo con "
              "los datos hasta ese mes, de modo que ningún mes usa información posterior, aunque sí los datos revisados "
              "de hoy. La brecha del último mes cambia cuando llegan datos nuevos. El Banco Central estima la suya con "
              "modelos y no la publica como serie, así que esta es una estimación estadística, muy inestable en 2020 y "
              "2021. Las reglas no son una recomendación: no consideran el tipo de cambio, los riesgos ni el horizonte de "
              "dos años en que el Banco Central busca la meta.",
              "The gap is the distance, in %, between the seasonally adjusted non-mining IMACEC and its Hodrick-Prescott "
              "trend (λ = 129,600, the usual value for monthly data). The filter is run each month with the data up to "
              "that month only, so no month uses later information, although it does use today's revised data. The "
              "latest month's gap changes when new data arrive. The Banco Central estimates its own with models and does "
              "not publish it as a series, so this is a statistical estimate, very unstable in 2020 and 2021. The rules "
              "are not a recommendation: they leave out the exchange rate, the risks and the two-year horizon over which "
              "the Banco Central aims at the target."),
        ]),
        Topic("sorpresas", t("Sorpresas", "Surprises"), [
            t("IPC: la variación mensual que publica el INE menos la mediana de la última Encuesta de Operadores Financieros "
              "del mismo mes, que pregunta por ese mes. Imacec: la variación en 12 meses menos la mediana de la Encuesta de "
              "Expectativas Económicas del mes siguiente, que pregunta por el mes anterior.",
              "CPI: INE's monthly change minus the median of the last traders' survey (EOF) of the same month, which asks "
              "about that month. IMACEC: the 12-month change minus the median of the following month's economists' survey "
              "(EEE), which asks about the month before."),
            t("Índices de sorpresas (Mercados): cada sorpresa se divide por la desviación estándar de las sorpresas de su "
              "serie sin marzo de 2020 a diciembre de 2021 y se limita a ±3. El índice promedia todas las sorpresas hasta "
              "cada mes con pesos que se reducen a la mitad cada tres meses, el diseño habitual de los índices de sorpresas "
              "económicas, que combinan muchas publicaciones. Las encuestas del Banco Central solo preguntan por el IPC y el "
              "Imacec, así que cada índice descansa en una serie, y el del Imacec usa las cifras de hoy, con sus revisiones.",
              "Surprise indices (Mercados): each surprise is divided by the standard deviation of its series' surprises "
              "without March 2020 to December 2021 and capped at ±3. The index averages all the surprises up to each month "
              "with weights that halve every three months, the usual design of economic surprise indices, which pool many "
              "releases. The Banco Central's surveys only ask about the CPI and the IMACEC, so each index rests on one "
              "series, and the IMACEC's uses today's figures, revisions included."),
            t("Sorpresas de política: la TPM decidida en cada reunión menos la mediana de la última EOF tomada en las tres "
              "semanas previas, que pregunta por la TPM de la próxima reunión. Las reuniones son las de los comunicados que "
              "lista la página de documentos del Banco Central. Como apoyo, se compara cada sorpresa con el cambio de la "
              "tasa swap a 90 días del día de la reunión al día hábil siguiente: el Banco Central comunica sus decisiones "
              "después del cierre, y el cambio de ese mismo día casi no se relaciona con la sorpresa.",
              "Policy surprises: the rate set at each meeting minus the median of the last EOF taken in the three weeks "
              "before, which asks about the rate to be set at the next meeting. The meetings are those whose statements the "
              "Banco Central's documents page lists. As support, each surprise is compared with the 90-day swap rate's "
              "change from the meeting day to the next trading day: the Banco Central announces its decisions after the "
              "close, and the change on the meeting day itself hardly relates to the surprise."),
        ]),
        Topic("tendencia", t("Tendencia de la inflación", "Inflation trend"), [
            t("Con los índices por producto del IPC que publica el INE (canasta 2023, unos 300 productos) se calcula la variación "
              "en 12 meses de cada producto. Cada uno pesa su ponderación en la canasta por su índice de hace un año: con esos "
              "pesos, el promedio de todas las variaciones es exactamente la variación del IPC, lo que sirve de control. La "
              "mediana ponderada es la variación del producto en que la ponderación acumulada, de menor a mayor alza, llega a la "
              "mitad. La media recortada promedia el 80% central de la ponderación, sin el 10% de cada extremo. También se "
              "informa qué parte de la canasta subió más de 3% en 12 meses, la meta del Banco Central.",
              "From INE's CPI indices by product (2023 basket, about 300 products) we compute each product's 12-month change. "
              "Each weighs its basket weight times its index a year earlier: with those weights the average of all the changes is "
              "exactly the CPI's change, which serves as a check. The weighted median is the change of the product at which the "
              "cumulative weight, from the smallest rise to the largest, reaches half. The trimmed mean averages the middle 80% "
              "of the weight, leaving out 10% at each end. We also report how much of the basket rose more than 3% over 12 "
              "months, the Banco Central's target."),
        ]),
        Topic("seguimiento", t("Seguimiento del PIB", "GDP tracker"), [
            t("El Imacec desestacionalizado del Banco Central es la mejor guía mensual del PIB. Su promedio trimestral, con los "
              "meses aún no publicados fijados en el último nivel conocido (un arrastre, no un pronóstico), da la variación del "
              "trimestre anualizada y en 12 meses. La página compara esa cifra con el PIB oficial de los trimestres ya "
              "publicados.",
              "The Banco Central's seasonally adjusted IMACEC is the best monthly guide to GDP. Its quarterly average, with "
              "the months not yet published held at the latest level (a carry-over, not a forecast), gives the quarter's change "
              "at an annual rate and over 12 months. The page compares that number with official GDP for quarters already out."),
            t("Por sector: las contribuciones al crecimiento en 12 meses del Imacec que publica el Banco Central (minería, "
              "industria, resto de bienes, comercio, servicios e impuestos), que suman la variación total.",
              "By sector: the Banco Central's contributions to the IMACEC's 12-month growth (mining, manufacturing, other goods, "
              "commerce, services and taxes), which add up to the total change."),
        ]),
        Topic("comercio-metodo", t("Comercio internacional", "Trade"), [
            t("Exportaciones FOB e importaciones CIF (con fletes y seguros) en dólares, del Banco Central. Para la balanza se "
              "usan las importaciones FOB, como en la cifra oficial. Los flujos mensuales son muy variables, así que se muestran "
              "sumas de 12 meses y variaciones de tres meses frente a los mismos tres de un año antes. Las cifras semanales "
              "dividen cada mes en períodos que terminan los días 7, 15, 23 y el último del mes, y suman el dato mensual. El "
              "cobre en toneladas viene de Cochilco, vía el Banco Central.",
              "FOB exports and CIF imports (freight and insurance included) in dollars, from the Banco Central. The balance uses "
              "FOB imports, as the official figure does. Monthly flows are volatile, so the page shows 12-month sums and the "
              "last three months against the same three a year earlier. Weekly figures split each month into periods ending on "
              "the 7th, 15th, 23rd and the last day, and add up to the monthly number. Copper tonnage comes from Cochilco, via "
              "the Banco Central."),
            t(f"Los precios del cobre, el litio y el petróleo se muestran como índices (promedio de {BASE_YEAR} = 100) para "
              "comparar sus movimientos en un mismo eje. El cobre usa promedios mensuales hasta septiembre de 2012 y precios "
              "diarios desde entonces. El texto da los precios en dólares. El litio y el petróleo son valores referenciales "
              "de fuentes internacionales que publica el Banco Central. El WTI suele llegar con una semana de rezago.",
              f"Copper, lithium and oil prices are shown as indices ({BASE_YEAR} average = 100) to compare their moves on one "
              "axis. Copper uses monthly averages to September 2012 and daily prices since. The text gives the prices in "
              "dollars. Lithium and oil are reference values from international sources published by the Banco Central. "
              "WTI usually arrives a week late."),
            t("Flujos de capital: la cuenta financiera mensual de la balanza de pagos del Banco Central, en sumas de 12 meses. "
              "Sigue el sexto manual del FMI: un flujo positivo de pasivos (inversión extranjera directa en Chile, compras "
              "netas de acciones y bonos chilenos por no residentes) es dinero que entra. Uno positivo de activos (inversión "
              "de cartera de los fondos de pensiones en el exterior, reservas) es dinero que residentes ponen afuera. La "
              "posición de inversión internacional neta son los activos menos los pasivos con el exterior al cierre de cada "
              "trimestre, como porcentaje del PIB que calcula el Banco Central. La deuda externa bruta, la parte de los "
              "pasivos que es deuda. Una verificación suma los flujos mensuales de 12 meses y los compara con las cifras "
              "trimestrales del Banco Central.",
              "Capital flows: the Banco Central's monthly balance-of-payments financial account, as 12-month sums. It follows "
              "the IMF's sixth manual: a positive flow of liabilities (foreign direct investment in Chile, non-residents' net "
              "purchases of Chilean shares and bonds) is money coming in. A positive flow of assets (pension funds' portfolio "
              "investment abroad, reserves) is money residents put abroad. The net international investment position is "
              "assets minus liabilities with the rest of the world at the end of each quarter, as the Banco Central's share "
              "of GDP. Gross external debt is the part of the liabilities that is debt. A check adds up 12 months of the "
              "monthly flows and compares them with the Banco Central's quarterly figures."),
            t("Crédito comercial entre empresas: los indicadores experimentales del Banco Central basados en las facturas "
              "electrónicas de ventas dentro de Chile reparten las ventas entre empresas por tramo de plazo, los días entre "
              "la emisión de la factura y su vencimiento (al contado, 1 a 30, 31 a 60, 61 a 90 y más de 90), con el plazo "
              "promedio de cada tramo. El sitio suma 12 meses de ventas para mostrar qué parte fue al contado y qué parte a "
              "más de 30 días, y pondera el plazo de cada tramo por sus ventas para el plazo promedio de las ventas a "
              "crédito. El vencimiento es el pactado, no la fecha en que se pagó. Para 2022, el método da 59,9% de las "
              "ventas a 30 días o menos y 76,0% con algún plazo, frente al 60% y 77% de la nota técnica del Banco Central "
              "(noviembre de 2023), con los datos revisados desde entonces.",
              "Trade credit between firms: the Banco Central's experimental indicators from the electronic invoices of sales "
              "within Chile split sales between firms by credit tranche, the days between the invoice's issue and its due "
              "date (on the spot, 1 to 30, 31 to 60, 61 to 90 and more than 90), with each tranche's average term. The site "
              "adds up 12 months of sales to show the share paid on the spot and the share at more than 30 days, and weights "
              "each tranche's term by its sales for the average term of sales on credit. The due date is the agreed one, not "
              "the day the invoice was paid. For 2022 the method gives 59.9% of sales at 30 days or less and 76.0% with some "
              "credit, against the 60% and 77% in the Banco Central's technical note (November 2023), with the data revised "
              "since."),
        ]),
        Topic("simulador-deuda", t("Simulador de deuda", "Debt simulator"), [
            t("La deuda bruta al cierre de cada año, como % del PIB, sigue la identidad d = d₋₁ / ((1 + g)(1 + π)) + déficit + "
              "otros flujos, con g el crecimiento real del PIB y π la inflación de su deflactor. Parte de la deuda que "
              "proyecta el último Informe de Finanzas Públicas para el año en curso. El balance es el efectivo que ese "
              "informe proyecta para el año siguiente y luego las metas de balance estructural del Decreto de Política "
              "Fiscal, como si el ciclo se cerrara, la última mantenida hasta el final. Los otros flujos son todo lo que "
              "mueve la deuda además del déficit (el reajuste de la deuda en UF, el tipo de cambio, los bonos de "
              "reconocimiento, los aportes a los fondos soberanos). Su valor por defecto es el promedio que implica la "
              "trayectoria de deuda del mismo informe con los supuestos por defecto, de modo que la simulación termina el "
              "horizonte del informe cerca de él. El crecimiento por defecto es la mediana de largo plazo de la Encuesta de "
              "Expectativas Económicas y la inflación, la meta del Banco Central. Es una cuenta, no un pronóstico.",
              "Gross debt at the end of each year, as % of GDP, follows the identity d = d₋₁ / ((1 + g)(1 + π)) + deficit + "
              "other flows, with g real GDP growth and π its deflator's inflation. It starts from the debt the latest public "
              "finance report projects for the current year. The balance is the actual balance that report projects for the "
              "next year, then the fiscal policy decree's structural balance targets, as if the cycle closed, the last one "
              "held to the end. Other flows are whatever moves debt besides the deficit (the UF indexation of debt, the "
              "exchange rate, recognition bonds, contributions to the sovereign funds). Their default is the average the "
              "same report's debt path implies with the default assumptions, so the simulation ends the report's horizon "
              "close to it. Default growth is the economists' survey's long-run median and inflation the Banco Central's "
              "target. It is arithmetic, not a forecast."),
        ]),
        Topic("fiscal-metodo", t("Cuentas fiscales y crédito", "Public finances and credit"), [
            t("Ingresos y gastos del Gobierno Central total, base devengada, de la Dirección de Presupuestos tal como los publica "
              "el Banco Central. El balance en 12 meses como % del PIB usa el PIB nominal de los cuatro trimestres más recientes "
              "disponibles, y coincide con el que informa la Dipres (−1,5% del PIB en octubre de 2026). Las variaciones reales "
              "deflactan las sumas de 12 meses con el IPC promedio del mismo período.",
              "Revenue and spending of the total central government, accrual basis, from the budget office (Dipres) as the "
              "Banco Central publishes them. The 12-month balance as % of GDP uses nominal GDP over the latest four quarters "
              "available, and matches the one Dipres reports (−1.5% of GDP in October 2026). Real changes deflate the 12-month "
              "sums by the average CPI of the same period."),
            t("Qué mueve la recaudación y el gasto: cada parte se suma en 12 meses y se deflacta por el IPC promedio de esos "
              "meses. Su aporte es su variación real dividida por el total de los 12 meses anteriores, de modo que los aportes "
              "suman la variación real del total. La recaudación es la del Gobierno Central presupuestario, que la BDE "
              "detalla por impuesto: IVA, impuestos a la renta (netos de devoluciones, con la declaración anual de "
              "abril), específicos (combustibles y tabaco) y el resto. El gasto es el total del Gobierno Central: el gasto "
              "corriente por tipo más la inversión y las transferencias de capital. Sus partes suman el total publicado. Con "
              "este método, la recaudación de 2023 cayó 16,6% real frente a 2022, la misma cifra que publica la Dipres.",
              "What drives revenue and spending: each part is summed over 12 months and deflated by the average CPI of those "
              "months. Its contribution is its real change divided by the total of the previous 12 months, so the "
              "contributions add up to the total's real change. Tax revenue is the budgetary central government's, which the BDE "
              "details by tax: VAT, income taxes (net of refunds, with April's annual return), specific "
              "taxes (fuels and tobacco) and the rest. Spending is the total central government's: current spending by type "
              "plus investment and capital transfers. Its parts add up to the published total. By this method, tax revenue fell "
              "16.6% in real terms in 2023 from 2022, the same figure Dipres publishes."),
            t("Regla fiscal: el balance estructural (o cíclicamente ajustado) estima el balance que tendría el fisco con el PIB "
              "en su tendencia y el cobre y el litio a sus precios de referencia. Cada año es la cifra de cierre que la Dipres "
              "publicó con la metodología y las cuentas nacionales de su momento, no una reestimación de toda la historia. Las "
              "metas son las de los decretos de política fiscal vigentes en cada año, con su fuente en "
              "registry/fiscal_targets.csv. El ancla de deuda bruta de 45% del PIB, la del Decreto N°486 de 2026. Para los años "
              "sin cifra de cierre, el sitio muestra las proyecciones del último Informe de Finanzas Públicas trimestral: "
              "el balance efectivo y el estructural de las tablas de su anexo I (el año en curso y, en el informe del tercer "
              "trimestre, el del presupuesto) y la deuda bruta de mediano plazo. Los fondos "
              "soberanos y los demás activos del Tesoro son valores de mercado a fin de mes en dólares, del reporte de activos "
              "consolidados del Tesoro Público.",
              "Fiscal rule: the structural (cyclically adjusted) balance estimates the balance the treasury would have with GDP "
              "at its trend and copper and lithium at their reference prices. Each year is the closing figure Dipres published "
              "with the methodology and national accounts of its time, not a re-estimate of the whole history. The targets are "
              "those of the fiscal policy decrees in force each year, with their source in registry/fiscal_targets.csv. The "
              "45% of GDP anchor for gross debt is Decree No. 486 of 2026's. For the years without a closing figure, the site "
              "shows the projections of the latest quarterly public finance report: the actual and structural balances from "
              "its annex I tables (the current year and, in the third-quarter report, the budget year) and medium-term gross "
              "debt. The sovereign funds and the Treasury's other "
              "assets are month-end market values in dollars, from the report on the Treasury's consolidated assets."),
            t("Crédito: saldos de colocaciones de los bancos por tipo de deudor, deflactados por el IPC, y tasas promedio de los "
              "créditos nuevos del mes (la de vivienda es real, en UF).",
              "Credit: banks' loan stocks by type of borrower, deflated by the CPI, and the average rates on the month's new loans "
              "(the housing rate is real, in UF)."),
        ]),
        Topic("trabajo-metodo", t("Holgura laboral, regiones y vivienda", "Labor slack, regions and housing"), [
            t("Avisos por desocupado: el índice de avisos laborales de internet (promedio de 3 meses) dividido por los "
              "desocupados desestacionalizados (ocupados por la tasa de desocupación, ambos del INE), con 2019 = 100. Una "
              "versión chilena de la razón entre vacantes y desocupados. Las tasas de desocupación regionales son trimestres "
              "móviles sin desestacionalizar, con más error muestral que la nacional, y lo mismo vale para los ocupados y la "
              "informalidad por región: cada trimestre se compara con el mismo de un año antes. Los ocupados de las dieciséis "
              "regiones suman los del país. La vivienda frente a salarios divide el índice de precios de vivienda del Banco "
              "Central por el índice de remuneraciones del INE.",
              "Job ads per unemployed: the internet job-ads index (3-month average) over the seasonally adjusted number of "
              "unemployed (employed times the unemployment rate, both from INE), 2019 = 100. A Chilean version of the "
              "vacancies-to-unemployed ratio. Regional unemployment rates are unadjusted rolling quarters with more sampling "
              "error than the national one, and so are employment and informality by region: each quarter is compared with "
              "the same one a year earlier. The sixteen regions' employed add up to the country's. Homes against wages divides "
              "the Banco Central's house price index by INE's wage index."),
            t("La curva de Beveridge pone cada mes en un plano: la tasa de desocupación desestacionalizada en el eje horizontal "
              "y, en el vertical, el mismo índice de avisos (promedio de 3 meses) dividido por la fuerza de trabajo "
              "desestacionalizada (ocupados / (1 − tasa)), con 2019 = 100. Dividir por la fuerza de trabajo y no por los "
              "desocupados deja los dos ejes independientes, como en la curva de vacantes y desempleo. El trazo se separa en "
              "2017–2019, 2020–2021 y desde 2022. Cada tramo empieza donde termina el anterior.",
              "The Beveridge curve places each month on a plane: the seasonally adjusted unemployment rate on the horizontal axis "
              "and, on the vertical one, the same job-ads index (3-month average) over the seasonally adjusted labor force "
              "(employed / (1 − rate)), 2019 = 100. Dividing by the labor force rather than by the unemployed keeps the two axes "
              "independent, as in the vacancy and unemployment curve. The path is split into 2017–2019, 2020–2021 and since "
              "2022. Each part starts where the one before ends."),
            t("Permisos de edificación: viviendas y superficie autorizadas en obras nuevas, sin ampliaciones, según las "
              "estadísticas de edificación del INE (que el Banco Central republica). La lectura compara enero hasta el último "
              "mes con los mismos meses del año anterior, como el boletín del INE. El gráfico usa sumas de 12 meses. "
              "Algunos diciembres concentran muchos permisos (más de 24 mil viviendas en 2015, 2022 y 2024, frente a unas "
              "10 mil en un mes típico), así que las sumas de 12 meses saltan cuando entra o sale uno de ellos.",
              "Building permits: dwellings and floor area authorized in new works, without extensions, from INE's building "
              "statistics (republished by the Banco Central). The reading compares January through the latest month with the "
              "same months a year earlier, as INE's bulletin does. The chart uses 12-month sums. Some Decembers bunch many "
              "permits (more than 24 thousand dwellings in 2015, 2022 and 2024, against about 10 thousand in a typical "
              "month), so 12-month sums jump when one of them enters or leaves the window."),
            t("Subutilización e informalidad vienen de los cuadros estadísticos de la ENE en el sitio del INE (indicadores "
              "complementarios a la tasa de desocupación e informalidad laboral), que Latido descarga cada mañana. Con DO "
              "desocupados, ID iniciadores disponibles, FT fuerza de trabajo, TPI ocupados a tiempo parcial involuntario y FTP "
              "fuerza de trabajo potencial: SU1 = (DO + ID) / (FT + ID). SU2 suma TPI al numerador. SU3 = (DO + ID + FTP) / "
              "(FT + ID + FTP). SU4 suma TPI y FTP. La tasa de ocupación informal divide a los ocupados informales por todos los "
              "ocupados. Una verificación recalcula las tasas con los niveles y compara la desocupación del cuadro con la que "
              "publica la BDE para el mismo trimestre.",
              "Underutilization and informality come from the ENE's statistical tables on INE's website (complementary "
              "indicators to the unemployment rate, and labor informality), which Latido downloads every morning. With DO "
              "unemployed, ID available starters, FT labor force, TPI involuntary part-time workers and FTP potential labor force: "
              "SU1 = (DO + ID) / (FT + ID). SU2 adds TPI to the numerator. SU3 = (DO + ID + FTP) / (FT + ID + FTP). SU4 adds TPI "
              "and FTP. The informal employment rate divides informal employment by all employment. A check rebuilds the rates "
              "from the levels and compares the table's unemployment rate with the one the BDE publishes for the same quarter."),
            t("El empleo por sector es el de los boletines de empleo del INE: los ocupados según la actividad económica de "
              "su lugar de trabajo, veinte secciones sin los organismos extraterritoriales, en la BDE desde 2013. El cuadro "
              "de informalidad del INE los clasifica en cambio por la empresa que les paga, lo que lleva a los trabajadores "
              "subcontratados (en la minería, por ejemplo) a los servicios administrativos. Amplitud: el peso en el empleo de "
              "un año antes de los sectores cuyo empleo creció en 12 meses. Dispersión (Lilien, 1982): la raíz de la suma de "
              "w_i (g_i − g)², con g_i el crecimiento de cada sector, w_i su peso un año antes y g el del total, que es el "
              "promedio ponderado de los g_i. La productividad aparente divide el PIB "
              "trimestral a precios encadenados por las horas efectivas trabajadas a la semana (ocupados que declararon horas "
              "por su promedio de horas efectivas, incluidos los ausentes) o por los ocupados, en el trimestre calendario. No "
              "se ajusta por la composición del empleo, que explica el salto de 2020 y 2021, cuando se perdieron sobre todo "
              "empleos de baja productividad.",
              "Employment by sector is the one in INE's employment bulletins: the employed by the economic activity of their "
              "place of work, twenty sections without extraterritorial bodies, in the BDE since 2013. INE's informality table "
              "classifies them by the firm that pays them instead, which moves outsourced workers (in mining, say) to "
              "administrative services. Breadth: the share of last year's employment in sectors whose employment grew over "
              "12 months. Dispersion (Lilien, 1982): the square root of the sum of w_i (g_i − g)², with g_i each sector's "
              "growth, w_i its share a year earlier and g the total's, which is the weighted average of the g_i. Apparent "
              "productivity divides quarterly GDP at chained "
              "prices by effective weekly hours worked (people who reported hours times their average effective hours, absent "
              "workers included) or by the number employed, in the calendar quarter. It is not adjusted for the composition of "
              "employment, which explains the jump in 2020 and 2021, when mostly low-productivity jobs were lost."),
            t("PIB por región: las cuentas regionales trimestrales del Banco Central (volumen encadenado, referencia 2018) no "
              "están desestacionalizadas, así que cada trimestre se compara con el mismo de un año antes, como lo informa el "
              "Banco Central, y los últimos cuatro trimestres con los cuatro anteriores, que suavizan los vaivenes de la "
              "minería. Lo mismo vale para el consumo de los hogares y las exportaciones de bienes por región, que son los "
              "bienes producidos en cada región. El peso de cada región es su PIB a precios corrientes del último año "
              "publicado sobre la suma de las dieciséis regiones. Esa suma excluye los impuestos sobre los productos y lo que "
              "no se asigna a una región.",
              "GDP by region: the Banco Central's quarterly regional accounts (chained volume, 2018 reference) are not "
              "seasonally adjusted, so each quarter is compared with the same one a year earlier, as the Banco Central reports "
              "it, and the last four quarters with the four before, which smooth out mining's swings. The same goes for "
              "household consumption and goods exports by region, the goods produced in each region. Each region's share is "
              "its GDP at current prices in the latest published year over the sum of the sixteen regions. That sum leaves "
              "out taxes on products and what is not assigned to a region."),
            t("Comparar regiones: en Actividad y en Empleo, los gráficos regionales muestran hasta cuatro regiones que el "
              "lector elige, frente al total en gris: el del país en Empleo y la suma de las regiones en Actividad. De "
              "partida muestran las cuatro regiones con el mayor PIB a precios corrientes en el último año publicado, que "
              "en cada año desde 2013 han sido la Metropolitana, Antofagasta, Valparaíso y Biobío. La elección vale para las "
              "dos páginas y para ambos idiomas, y queda guardada en el navegador del lector, no en el sitio.",
              "Compare regions: on Actividad and Empleo, the regional charts show up to four regions the reader picks, against "
              "the whole in gray: the country on Empleo and the sum of the regions on Actividad. They start with the four "
              "regions with the largest GDP at current prices in the latest published year, which in every year since 2013 "
              "have been the Metropolitan Region, Antofagasta, Valparaíso and Biobío. The choice applies to both pages and both "
              "languages, and is kept in the reader's browser, not on the site."),
            t("Demanda: el ritmo trimestral anualizado usa los volúmenes desestacionalizados del Banco Central. La comparación "
              "con un año antes usa las series originales, como las informa el Banco Central. Crecimiento esperado: la "
              "mediana de la Encuesta de Expectativas Económicas para cada año, por mes de encuesta. El crecimiento efectivo "
              "de un año compara sus cuatro trimestres con los cuatro del año anterior (serie original).",
              "Demand: the annualized quarterly pace uses the Banco Central's seasonally adjusted volumes. The comparison with "
              "a year earlier uses the original series, as the Banco Central reports it. Expected growth: the Economic "
              "Expectations Survey's median for each year, by survey month. A year's actual growth compares its four quarters "
              "with the previous year's four (original series)."),
            t("Hogares: el ingreso disponible bruto de los hogares e instituciones sin fines de lucro (cuentas nacionales por "
              "sector institucional) se divide en cada trimestre por el deflactor del consumo privado y se comparan los "
              "últimos cuatro trimestres con los cuatro anteriores. La tasa de ahorro y la deuda como porcentaje del ingreso "
              "disponible son las del Banco Central.",
              "Households: the gross disposable income of households and non-profit institutions serving them (national "
              "accounts by institutional sector) is divided each quarter by the private consumption deflator, and the last "
              "four quarters are compared with the four before. The saving rate and debt as a share of disposable income are "
              "the Banco Central's."),
            t("Tasas ajustadas por edad: la tasa de participación (u ocupación) de cada tramo de edad de la ENE (15–24, 25–34, "
              "35–44, 45–54, 55–64, 65 y más) ponderada por su peso promedio en la población de 15 años y más en 2019. La "
              "diferencia con la tasa observada mide el efecto de la composición "
              "por edad. Una verificación comprueba que los seis tramos reproducen la tasa nacional.",
              "Age-adjusted rates: each ENE age group's participation (or employment) rate (15–24, 25–34, 35–44, 45–54, "
              "55–64, 65 and over) weighted by its average share of the population aged 15 and over in 2019. The gap with "
              "the actual rate measures the effect of the age mix. A check "
              "confirms that the six groups reproduce the national rate."),
            t("Alza de la desocupación desde su mínimo: la tasa desestacionalizada del INE menos su valor más bajo de los 12 "
              "meses anteriores, en puntos. Sigue la idea de la regla de Sahm, que en Estados Unidos compara el promedio de "
              "tres meses de la tasa mensual con su mínimo del último año. Como la ENE ya promedia tres meses (trimestres "
              "móviles), se usa la tasa publicada. El umbral de 0,5 puntos se calibró con datos de Estados Unidos y en Chile "
              "se ha alcanzado con más frecuencia, así que se muestra como referencia, no como pronóstico.",
              "Rise in unemployment from its low: INE's seasonally adjusted rate minus its lowest value in the previous 12 "
              "months, in points. It follows the idea of the Sahm rule, which in the United States compares the three-month "
              "average of the monthly rate with its low of the past year. Since the ENE already averages three months "
              "(moving quarters), the published rate is used. The 0.5-point threshold was calibrated on US data and has been "
              "reached more often in Chile, so it is shown as a reference, not a forecast."),
            t("Gatillo de los giros adicionales: Chile tiene su propia regla en la ley del seguro de cesantía (artículo 25 de "
              "la Ley 19.728). Cuando la tasa de desocupación nacional del INE (trimestre móvil, sin desestacionalizar) supera "
              "en un punto su promedio de los cuatro años anteriores, quienes cobran del Fondo de Cesantía Solidario reciben "
              "dos pagos adicionales. El sitio muestra el cálculo que publica la Superintendencia de Pensiones, con cada "
              "trimestre fechado por su último mes.",
              "The extra-payments trigger: Chile has its own rule in the unemployment-insurance law (article 25 of Law "
              "19,728). When INE's national unemployment rate (moving quarter, not seasonally adjusted) exceeds its average "
              "of the previous four years by one point, people paid from the Fondo de Cesantía Solidario get two extra "
              "payments. The site shows the calculation the Superintendencia de Pensiones publishes, with each quarter "
              "dated by its last month."),
            t("Compraventas con factura electrónica: el indicador experimental del Banco Central (CVAE) con las facturas "
              "electrónicas del SII, en pesos corrientes, por actividad del vendedor y comparado con el mismo mes del año "
              "anterior. No se deflacta: las ventas entre empresas siguen a los precios del productor más que al IPC.",
              "Purchases and sales in electronic invoices: the Banco Central's experimental indicator (CVAE) from the SII's "
              "electronic invoices, in current pesos, by the seller's activity, compared with the same month a year earlier. "
              "It is not deflated: sales between firms follow producer prices more than the CPI."),
            t("Incertidumbre: el índice diario de incertidumbre económica (IDIE) del Banco Central, en promedio de 30 días y "
              "comparado con su propia historia, y los índices de incertidumbre de política económica (EPU) de Chile y mundial, "
              "construidos a partir de noticias de prensa, tal como los publica la BDE.",
              "Uncertainty: the Banco Central's daily economic uncertainty index (IDIE), as a 30-day average compared with its "
              "own history, and the economic policy uncertainty (EPU) indices for Chile and the world, built from newspaper "
              "coverage, as the BDE publishes them."),
            t("Flujos del mercado laboral: con las bases de datos de la ENE que publica el INE, se sigue a las mismas personas "
              "(identificador idrph) en dos trimestres móviles separados por tres meses (las viviendas permanecen seis "
              "trimestres en la muestra). Cada tasa es el peso, con el factor del primer trimestre, de quienes estaban en un "
              "estado (ocupado, desocupado o fuera de la fuerza de trabajo) y tres meses después estaban en otro, sobre el peso "
              "de quienes estaban en el primero. Solo cuentan las personas encontradas en ambos trimestres (unos dos tercios). "
              + ("Para corregir esa pérdida de muestra, la tabla de flujos se ajusta a los márgenes: se escala, por ajuste "
                 "proporcional iterativo, hasta que sus filas sumen los ocupados, desocupados e inactivos del primer trimestre "
                 "y sus columnas reproduzcan la composición del segundo, ambos según las muestras completas. Los flujos "
                 "ajustados reproducen así las tasas de ocupación y de desocupación publicadas. Las tasas sin ajustar quedan "
                 "en los datos del repositorio." if flows_adjusted else "Las tasas no corrigen esa pérdida de muestra."),
              "Labor market flows: with the ENE databases INE publishes, the same people (identifier idrph) are followed across "
              "two moving quarters three months apart (dwellings stay six quarters in the sample). Each rate is the weight, with "
              "the first quarter's factor, of those in one state (employed, unemployed or out of the labor force) who were in "
              "another three months later, over the weight of those in the first. Only people found in both quarters count "
              "(about two thirds). "
              + ("To correct for that loss of sample, the table of flows is margin-adjusted: it is scaled, by iterative "
                 "proportional fitting, until its rows add up to the first quarter's employed, unemployed and inactive and its "
                 "columns reproduce the second quarter's mix, both from the full samples. The adjusted flows thus reproduce "
                 "the published employment and unemployment rates. The unadjusted rates stay in the repository's data."
                 if flows_adjusted else "The rates are not corrected for that loss of sample.")),
            t("Por sexo y categoría: las tasas de desocupación de mujeres y hombres son las desestacionalizadas del INE. Los "
              "ocupados por categoría (asalariados, cuenta propia, empleadores, servicio doméstico y familiares no remunerados) "
              "son niveles sin desestacionalizar, comparados con el mismo trimestre móvil del año anterior. Electricidad y "
              "construcción: la generación eléctrica del Coordinador Eléctrico Nacional y el Imacon de la Cámara Chilena de la "
              "Construcción, tal como los publica la BDE, comparados con el mismo mes del año anterior.",
              "By sex and category: women's and men's unemployment rates are INE's seasonally adjusted ones. Employment by "
              "category (wage earners, own-account workers, employers, domestic service and unpaid family workers) is in "
              "unadjusted levels, compared with the same moving quarter a year earlier. Power and construction: the Coordinador "
              "Eléctrico Nacional's power generation and the Cámara Chilena de la Construcción's IMACON, as the BDE publishes "
              "them, compared with the same month a year earlier."),
        ]),
        Topic("precios", t("Cambios de precios (microdatos del IPC)", "Price changes (CPI microdata)"), [
            t("El INE publica, con rezago, los precios que levanta para el IPC: una fila por local, variedad y mes. Una cotización "
              "es comparable cuando se levantó en dos meses seguidos, con precio en ambos, sin reemplazo no comparable y con la "
              "misma cantidad y unidad. Cada mes se cuenta la proporción de cotizaciones comparables que subió, bajó o cambió, "
              "y la mediana del cambio absoluto entre las que cambiaron. No se pondera por la canasta.",
              "INE publishes, with a lag, the prices it collects for the CPI: one row per outlet, variety and month. A quote is "
              "comparable when it was collected in two consecutive months, with a price in both, no non-comparable replacement, "
              "and the same quantity and unit. Each month counts the share of comparable quotes that rose, fell or changed, "
              "and the median absolute change among those that changed. It is not weighted by the basket."),
            t("Precios rígidos y flexibles: para cada producto se calcula la proporción de sus cotizaciones comparables que "
              "cambió de precio de un mes al siguiente, sumando todos los meses desde 2024, y la duración implícita de un "
              "precio, −1/ln(1 − frecuencia) meses. Como en el IPC de precios rígidos de la Fed de Atlanta, los productos cuyo "
              "precio dura más de 4,3 meses son rígidos y el resto flexibles. Cada grupo se agrega con las ponderaciones de la "
              "canasta 2023 y los índices por producto del INE. Los productos sin microdatos quedan fuera.",
              "Sticky and flexible prices: for each product, the share of its comparable quotes whose price changed from one "
              "month to the next, pooling all months since 2024, and the implied duration of a price, −1/ln(1 − frequency) "
              "months. As in the Atlanta Fed's sticky-price CPI, products whose prices last more than 4.3 months are sticky and "
              "the rest flexible. Each group is aggregated with the 2023 basket weights and INE's indices by product. Products "
              "without microdata are left out."),
        ]),
        Topic("ipc", t("Dos historias del IPC", "Two CPI histories"), [
            t("El INE y el Banco Central empalman de forma distinta las canastas anteriores del IPC. Cada gráfico indica cuál usa: "
              "la serie empalmada del INE para el IPC total y el SAE, y el empalme de la canasta 2023 del Banco Central para el "
              "IPC sin volátiles.",
              "INE and the Banco Central splice earlier CPI baskets differently. Each chart says which it uses: INE's spliced "
              "series for headline CPI and SAE, and the Banco Central's 2023-basket splice for CPI excluding volatile items."),
        ]),
        Topic("calculadora", t("Calculadora de IPC, UF y UTM", "CPI, UF and UTM calculator"), [
            t("Usa el IPC del INE: la serie empalmada base 2023 desde diciembre de 2009 y el índice base diciembre 2008 del "
              "INE antes, unidos en diciembre de 2009, desde octubre de 1975, cuando el peso reemplazó al escudo. Para un mes "
              "y para 12 meses la variación es la que publicó el INE. Para otros períodos es la razón entre los índices de los "
              "dos meses, redondeada a un decimal: el índice empalmado tiene dos decimales, y sus razones difieren en una "
              "décima de la variación en 12 meses publicada en 9 de los 191 meses desde 2011. Entre 1976 y 2009 el índice "
              "reproduce todas las variaciones mensuales publicadas. El monto se reajusta por la variación, y hacia atrás se "
              "divide por ella. La UF es el valor diario del Banco Central y la UTM el valor mensual que fija el Servicio de "
              "Impuestos Internos. El cálculo se hace en el navegador con los valores que trae la página.",
              "It uses INE's CPI: the 2023-base spliced series from December 2009 and INE's December 2008-base index before "
              "it, joined in December 2009, from October 1975, when the peso replaced the escudo. Over one month and over 12 "
              "months the change is the one INE published. Over other spans it is the ratio of the two months' indices, "
              "rounded to one decimal: the spliced index has two decimals, and its ratios miss the published 12-month change "
              "by a tenth in 9 of the 191 months since 2011. From 1976 to 2009 the index reproduces every published monthly "
              "change. The amount is updated by the change, and divided by it going back. The UF is the Banco Central's daily "
              "value and the UTM the monthly value the Servicio de Impuestos Internos sets. The arithmetic runs in the "
              "browser on the values the page carries."),
        ]),
        Topic("encuestas", t("Encuestas y fechas", "Surveys and dates"), [
            t("Las encuestas de expectativas se fechan por su ronda: cada número se compara con la ronda anterior y se indica "
              "cuándo se levantó. Las tasas de la ENE son trimestres móviles fechados por su último mes.",
              "Expectation surveys are dated by round: each number is compared with the previous round and the survey date is "
              "given. ENE rates are rolling quarters dated by their last month."),
            t("La columna Publicado de las tablas toma la fecha de los calendarios del Banco Central y del INE, según el período "
              "de referencia de cada cifra. Si la publicación no figura en ellos, usa el día en que la cifra apareció por "
              "primera vez en la base de datos del Banco Central.",
              "The Released column of the tables takes the date from the Banco Central's and INE's calendars, matched by each "
              "figure's reference period. Where a release is not listed there, it uses the day the figure first appeared in "
              "the Banco Central's database."),
        ]),
        Topic("glosario", t("Glosario", "Glossary"), [
            t("Siglas y términos que usa el sitio.", "Acronyms and terms the site uses."),
        ], [t(es, en) for es, en in GLOSSARY]),
    ]
    verification = verification_topic(f, checks)
    if verification is not None:
        topics.append(verification)
    status = data_status_topic(f, d) if d is not None else None
    if status is not None:
        topics.append(status)
    return MethodsPage(t("Métodos", "Methods"), t("De dónde vienen los datos y cómo se calcula cada medida.",
                                                    "Where the data come from and how each measure is computed."), topics)


AUTHOR_PAGE = "https://hridaykarnani.com"


DATA_FOLDER = REPO + "/tree/main/data"
CONTACT_EMAIL = "hridaykarnani@gmail.com"  # where the suggestions form's answers go (the user's request)
FORM_ACTION = "https://formsubmit.co/" + CONTACT_EMAIL


def suggestions_form(f: F) -> ContactForm:
    t = f.t
    anchor = "" if f.es else "en-"
    back = SITE + "acerca/" + ("?enviado=1" if f.es else "?lang=en&enviado=1") + f"#{anchor}sugerencias"
    pages = [label for slug, label_es, label_en in NAV if slug != "acerca" for label in [t(label_es, label_en)]]
    return ContactForm(
        action=FORM_ACTION, next_url=back, subject=t("Latido: un mensaje desde Acerca de", "Latido: a message from About"),
        lang=f.lang.code,
        labels={"name": t("Nombre", "Name"), "email": t("Correo electrónico", "Email"),
                "kind": t("Tipo de comentario", "Kind of comment"), "page": t("Sobre qué página", "About which page"),
                "optional": t("opcional", "optional"), "message": t("Mensaje", "Message"), "send": t("Enviar", "Send"),
                "privacy": t("Usamos tus datos solo para responderte y no los publicamos. El mensaje se envía por "
                             "FormSubmit, un servicio externo.",
                             "We use your details only to reply to you and never publish them. The message is sent "
                             "through FormSubmit, an outside service."),
                "thanks": t("Gracias. Recibimos tu mensaje.", "Thank you. We received your message."),
                "trap": t("No completes este campo", "Leave this field empty")},
        kinds=[t("Algo que mejorar", "Something to improve"), t("Algo que me gusta", "Something I like"),
               t("Un dato que parece errado", "A number that looks wrong"), t("Una idea nueva", "A new idea"),
               t("Otro", "Other")],
        pages=[t("Todo el sitio", "The whole site")] + pages,
    )


def about_page(f: F) -> MethodsPage:
    """Acerca de: what the site is, who makes it and where its code and data are. The site's name stays out of the
    text (the user's request: no repeating it everywhere)."""
    t = f.t
    link = lambda url, text: Markup('<a href="{}">{}</a>').format(url, text)  # noqa: E731
    author = link(AUTHOR_PAGE, "Hriday Karnani")
    repo = link(REPO, "github.com/hridaykarnani/Latido")
    econvitals = link("https://econvitals.org", "Econvitals")
    folder_es, folder_en = link(DATA_FOLDER, "carpeta de GitHub"), link(DATA_FOLDER, "GitHub folder")
    harvard = Markup("<em>Harvard University</em>")
    topics = [
        Topic("que-es", t("Qué es", "What it is"), [
            t(Markup("Este sitio reúne los principales indicadores de la economía chilena y los actualiza cada día con "
                     "datos públicos del Banco Central, el INE y otras instituciones. Sigue el modelo de {}, el sitio de "
                     "Jason Furman sobre la economía de Estados Unidos: pocas estadísticas selectas, cada una con su "
                     "historia, y textos que describen lo que hicieron los números, sin pronósticos ni opiniones.")
              .format(econvitals),
              Markup("This site gathers the main indicators of Chile's economy and updates them every day with public "
                     "data from the Banco Central, INE and other institutions. It follows the model of {}, Jason Furman's "
                     "site on the US economy: a few select statistics, each with its history, and text that describes "
                     "what the numbers did, without forecasts or opinions.").format(econvitals)),
        ]),
        Topic("quien", t("Quién lo hace", "Who makes it"), [
            t(Markup("Es un proyecto de {}, estudiante de doctorado en Economía en {}.").format(author, harvard),
              Markup("It is a project by {}, a PhD student in Economics at {}.").format(author, harvard)),
            t("Claude, el modelo de IA de Anthropic, escribe el código, revisa los datos y redacta los textos con poca "
              "supervisión humana. Los errores pueden ocurrir: ante cualquier duda, se debe consultar la fuente oficial.",
              "Claude, Anthropic's AI model, writes the code, checks the data and drafts the text with little human "
              "supervision. Mistakes can happen: when in doubt, check the official source."),
        ]),
        Topic("codigo", t("Código y datos", "Code and data"), [
            t(Markup("El código es abierto: {}. Todas las series que usa el sitio, salvo los cierres del IPSA y otros datos "
                     "de mercado con licencia, están en la {}. Métodos explica de dónde viene cada dato y cómo se calcula "
                     "cada medida.").format(repo, folder_es),
              Markup("The code is open: {}. Every series the site uses, except the IPSA closes and other licensed market "
                     "data, is in the {}. Methods explains where each number comes from and how each measure is "
                     "computed.").format(repo, folder_en)),
        ]),
        Topic("sugerencias", t("Sugerencias", "Suggestions"), [
            t("Este sitio es un trabajo en curso. Nos encantaría conocer tus ideas: qué se puede mejorar, qué funciones te "
              "gustan y qué echas de menos. También nos sirve saber si algún dato parece errado.",
              "This site is a work in progress. We would be glad to hear your thoughts: what could be improved, which "
              "features you like and what you miss. It also helps to know if a number looks wrong."),
        ], form=suggestions_form(f)),
    ]
    return MethodsPage(t("Acerca de", "About"), t(
        "Qué es este sitio, quién lo hace, dónde están su código y sus datos, y cómo enviarnos sugerencias.",
        "What this site is, who makes it, where its code and data are, and how to send us suggestions."), topics)


# ---------------------------------------------------------------- render


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(SITE_DIR / "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals["href"] = href
    return env


def build(
    series_root: str | Path,
    out_dir: str | Path,
    *,
    now: datetime | None = None,
    calendar_path: str | Path | None = None,
    checks: dict | None = None,
) -> Path:
    """Render every page under ``out_dir``: index.html and <slug>/index.html, each with both languages."""
    now = now or datetime.now(timezone.utc)
    calendar_path = Path(calendar_path) if calendar_path is not None else ROOT / "registry" / "calendar.csv"
    d = Data(series_root, calendar_path, today=santiago(now).date())
    # The dateline and the footer: the last full check of the sources, or the last change if it is later.
    as_of = datetime.fromisoformat(d.current_as_of()) if d.current_as_of() else None
    env = _env()
    assets = {
        "css": Markup((SITE_DIR / "static" / "style.css").read_text(encoding="utf-8")),
        "js": Markup((SITE_DIR / "static" / "charts.js").read_text(encoding="utf-8") + "\n"
                     + (SITE_DIR / "static" / "search.js").read_text(encoding="utf-8") + "\n"
                     + (SITE_DIR / "static" / "tools.js").read_text(encoding="utf-8")),
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # The typeface (Archivo, SIL Open Font License), served beside the pages.
    import shutil

    (out / "fonts").mkdir(exist_ok=True)
    for font in (SITE_DIR / "static" / "fonts").iterdir():
        shutil.copyfile(font, out / "fonts" / font.name)

    fs = {"es": F(ES, today=santiago(now).date()), "en": F(EN, today=santiago(now).date())}
    sections = {code: section_pages(d, f) for code, f in fs.items()}
    from chilelatido.site.composite import compass_panel

    from chilelatido.site.front import how_to, week_note

    local = santiago(now).date()  # the week's note follows Santiago's calendar
    homes = {code: Home(tiles(d, f), [], [q_inflation(d, f), q_labor(d, f), q_activity(d, f), q_policy(d, f)], tables(d, f),
                        [], [p for p in [compass_panel(d, f)] if p is not None],
                        week_note(d, f, local), how_to(f)) for code, f in fs.items()}
    methods = {code: methods_page(f, d, checks) for code, f in fs.items()}
    abouts = {code: about_page(f) for code, f in fs.items()}

    # The search index covers every page and is embedded in each of them.
    from chilelatido.site.search import home_entries, index_json, methods_entries, page_entries

    names = {slug: (es, en) for slug, es, en in NAV}
    entries = home_entries(homes["es"], homes["en"], names[""])
    for page_es, page_en in zip(sections["es"], sections["en"]):
        entries += page_entries(page_es.slug, page_es, page_en)
    entries.append(["g", "calendario", "", *names["calendario"], "", "", "", ""])
    entries += methods_entries("metodos", methods["es"], methods["en"])
    entries += methods_entries("acerca", abouts["es"], abouts["en"])
    assets["search"] = index_json(entries)

    def depth(slug: str) -> str:  # the way back to the site's root from a page (correo/baja/ is two folders down)
        return "../" * (slug.count("/") + 1) if slug else ""

    def versions(slug: str, page_for) -> list[Version]:
        prefix = depth(slug)
        return [Version(code, strings(f, as_of, now), nav(prefix, slug, code), "" if code == "es" else "en-",
                        href(prefix, "", code), page_for(code, f)) for code, f in fs.items()]

    written: list[str] = []
    # The email pages (chilelatido/site/mailpages.py): the footer invites readers to subscribe once sign-up is open.
    from chilelatido.mail.send import load_settings
    from chilelatido.site.mailpages import mail_pages

    mail_settings = load_settings()
    assets["mail_live"] = bool(mail_settings.api and mail_settings.signup)

    def write(slug: str, template: str, vs: list[Version], title: str, description: str, *, js: str = "",
              noindex: bool = False) -> Path:
        canonical = SITE + (f"{slug}/" if slug else "")
        chart_data = safe_json(share_chart_data(page_charts(vs)))
        tools = page_tools(vs)
        page_assets = assets | ({"js": Markup(str(assets["js"]) + "\n" + js)} if js else {})  # str: Markup + str escapes
        html = env.get_template(template).render(versions=vs, title=title, description=description,
                                                 prefix=depth(slug), canonical=canonical, front=not slug,
                                                 chart_data=chart_data, tool_data=safe_json(tools) if tools else "",
                                                 noindex=noindex, **page_assets)
        if not noindex:
            written.append(canonical)
        folder = out / slug if slug else out
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "index.html"
        path.write_text(html, encoding="utf-8")
        for chart in page_charts(vs):
            if chart.csv:
                (folder / "datos").mkdir(exist_ok=True)
                (folder / "datos" / f"{chart.id}.csv").write_text(chart.csv, encoding="utf-8")
        return path

    home = write("", "index.html.j2", versions("", lambda code, f: homes[code]),
        "Latido: Indicadores Económicos de Chile",
        "Los indicadores económicos de Chile en una página: actividad, empleo, inflación, el Banco Central, la UF y el dólar, "
        "con datos oficiales actualizados cada día. In Spanish and English.")

    for i, page in enumerate(sections["es"]):
        write(page.slug, "section.html.j2", versions(page.slug, lambda code, f, i=i: sections[code][i]),
              f"{page.title} | Latido", page.intro)
    write("calendario", "calendar.html.j2", versions("calendario", lambda code, f: calendar_page(calendar_path, now.date(), f, d=d)),
          "Calendario | Latido", "Próximas publicaciones del Banco Central de Chile y del INE.")
    from chilelatido.site.ics import calendar_ics

    (out / "calendario" / "chilelatido.ics").write_text(calendar_ics(calendar_path, now.date(), now=now), encoding="utf-8")
    write("metodos", "methods.html.j2", versions("metodos", lambda code, f: methods[code]),
          "Métodos | Latido", "Fuentes y métodos de Latido.")
    write("acerca", "methods.html.j2", versions("acerca", lambda code, f: abouts[code]),
          "Acerca de | Latido", "Qué es Latido y quién lo hace.")
    mail_js = (SITE_DIR / "static" / "correo.js").read_text(encoding="utf-8")
    for slug, page_for, title, description, hidden in mail_pages(mail_settings):
        write(slug, "correo.html.j2", versions(slug, lambda code, f, page_for=page_for: page_for(f)), title, description,
              js=mail_js, noindex=hidden)
    # A sitemap for search engines. A project site cannot serve robots.txt (it would have to sit at the
    # root of hridaykarnani.github.io), so the sitemap is submitted directly when wanted.
    (out / "sitemap.xml").write_text(sitemap(written, (as_of or now).date()), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # The issued emails' web copies and charts (chilelatido.mail.archive): correo/<kind>/<date>/.
    from chilelatido.mail.archive import EMAILS, publish

    publish(EMAILS, out)
    return home


def sitemap(urls: list[str], lastmod) -> str:
    """The pages' addresses with the date of the latest data (both languages live on the same address)."""
    rows = "".join(f"  <url><loc>{u}</loc><lastmod>{lastmod.isoformat()}</lastmod></url>\n" for u in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + "</urlset>\n")


__all__ = ["about_page", "build", "calendar_page", "methods_page", "nav", "href", "Page"]
