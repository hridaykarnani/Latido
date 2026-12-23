"""The Dirección del Trabajo's monthly report on contract terminations ("Informe Mensual de Terminaciones de Contrato de
Trabajo"): workers named in termination notices (cartas de aviso de término de contrato) that employers register each
month, in total and under article 161, first paragraph, of the Labor Code ("necesidades de la empresa": dismissals for
the firm's needs, the cause the press follows as a sign of layoffs).

- Reports: one PDF a month (articles-<id>_archivo_01.pdf), all linked from LISTING, titled "Informe Mensual de
  Terminaciones de Contrato de Trabajo - <Mes> <Año>" until February 2026 and "Cartas de aviso de término de contrato -
  <Mes> <Año>" since. The DT publishes each two to three months after the month it covers (January 2026 on April 9, 2026).
- Cuadro 1 of each report: the last twelve months, workers in all notices and under art. 161 inc. 1, with their
  12-month changes. The year is printed once per year group, so the rows are dated from the table's title ("Desde 01
  septiembre 2025 al 31 agosto 2026") and must follow one another month by month.
- The notices are dated by the month the employer registered them, not by the end of the contract. They are not
  unemployment figures, and a notice need not end in a termination (the report says so). Each worker counts once per
  employer and month.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

import pandas as pd

from chilelatido.calendar import MONTHS, _fold

LISTING = "https://dt.gob.cl/portal/1629/w3-propertyvalue-188840.html"  # "Cartas de aviso de término de contrato"
# Reports were titled "Informe Mensual de Terminaciones de Contrato de Trabajo - <Mes> <Año>" until February 2026 and
# "Cartas de aviso de término de contrato - <Mes> <Año>" since March 2026.
TITLE = re.compile(r"(?:Informe Mensual de Terminaciones de Contrato de Trabajo|Cartas de aviso de t[ée]rmino de "
                   r"contrato)\s*-\s*([A-Za-zÁÉÍÓÚáéíóúñÑ]+)\s+(\d{4})")
PDF = re.compile(r"articles-(\d+)_archivo_01\.pdf")
SPAN = re.compile(r"Desde\s+01\s+([a-záéíóú]+)\s+(\d{4})\s+al\s+3[01]\s+([a-záéíóú]+)\s+(\d{4})", re.IGNORECASE)
ROW = re.compile(r"^\s*(?:(\d{4})\s+)?([A-Za-záéíóúÁÉÍÓÚ]+)\s+(\d{1,3}(?:\.\d{3})*)\s+(\d{1,3}(?:\.\d{3})*)\s+"
                 r"(-?\d+(?:,\d+)?)%\s+(-?\d+(?:,\d+)?)%\s*$")
COLUMNS = ["total", "art161", "total_yoy", "art161_yoy"]


def month_of(name: str, year: str | int) -> pd.Timestamp:
    return pd.Timestamp(int(year), MONTHS.index(_fold(name)) + 1, 1)


def _title_month(text: str) -> pd.Timestamp | None:
    found = TITLE.findall(" ".join((text or "").split()))
    if len(found) != 1:  # none, or a container that holds several reports
        return None
    try:
        return month_of(*found[0])
    except ValueError:
        return None


def report_pdfs(html: str, base: str = LISTING) -> dict[pd.Timestamp, str]:
    """Report month -> its PDF, from the listing page. The month comes from the link's title or text, or from the
    nearest enclosing element that names exactly one report. Reads both title styles."""
    from bs4 import BeautifulSoup

    out = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=PDF):
        month = _title_month(a.get("title", "")) or _title_month(a.get_text(" "))
        node = a.parent
        for _ in range(3):
            if month is not None or node is None:
                break
            month = _title_month(node.get_text(" "))
            node = node.parent
        if month is not None:
            out.setdefault(month, urljoin(base, a["href"]))
    return dict(sorted(out.items()))


def _number(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def parse_summary(pages: list[str]) -> pd.DataFrame:
    """Cuadro 1 as a frame indexed by month: workers in all notices (total) and under art. 161 inc. 1 (art161), and
    their 12-month changes in % as printed. Raises ValueError when no page holds the table with rows that follow the
    months of its title (the contents page names Cuadro 1 too, without rows)."""
    problems = []
    for text in pages:
        if "Cuadro 1" not in text:
            continue
        try:
            return _summary_table(text[text.index("Cuadro 1"):])
        except ValueError as exc:
            problems.append(str(exc))
    raise ValueError("; ".join(problems) or "no Cuadro 1 in the report")


def _summary_table(text: str) -> pd.DataFrame:
    span = SPAN.search(" ".join(text.split()))
    if span is None:
        raise ValueError("Cuadro 1 has no period in its title")
    first, last = month_of(span.group(1), span.group(2)), month_of(span.group(3), span.group(4))
    rows, expected = [], first
    for line in text.splitlines():
        found = ROW.match(line)
        if not found:
            continue
        year, name = found.group(1), found.group(2)
        try:
            month_of(name, year or expected.year)
        except ValueError:
            continue
        if MONTHS.index(_fold(name)) + 1 != expected.month or (year and int(year) != expected.year):
            raise ValueError(f"Cuadro 1: {name} {year or ''} where {expected:%Y-%m} was expected")
        rows.append((expected, *(_number(found.group(k)) for k in range(3, 7))))
        expected += pd.DateOffset(months=1)
        if expected > last:
            break
    frame = pd.DataFrame(rows, columns=["month"] + COLUMNS).set_index("month")
    if frame.empty or frame.index[0] != first or frame.index[-1] != last:
        raise ValueError(f"Cuadro 1: rows for {len(frame)} months, expected {first:%Y-%m} to {last:%Y-%m}")
    check(frame)
    return frame


def check(frame: pd.DataFrame) -> None:
    """Refuse counts that cannot be right: notices under art. 161 are part of all notices, and both are in the range
    seen since 2019 (tens of thousands to a few hundred thousand a month)."""
    if ((frame["art161"] <= 0) | (frame["art161"] > frame["total"])).any():
        raise ValueError("Cuadro 1: art. 161 notices not between zero and the total")
    if ((frame["total"] < 50_000) | (frame["total"] > 600_000)).any():
        raise ValueError("Cuadro 1: a monthly total out of range")
    if (frame[["total_yoy", "art161_yoy"]].abs() > 200).any().any():
        raise ValueError("Cuadro 1: a 12-month change out of range")


def merge(reports: dict[pd.Timestamp, pd.DataFrame]) -> pd.DataFrame:
    """One row per month: each month from the newest report that covers it (revisions win). Adds the report month."""
    frames = []
    for report, frame in sorted(reports.items()):
        frames.append(frame.assign(report=report.strftime("%Y-%m-%d")))
    if not frames:
        return pd.DataFrame(columns=COLUMNS + ["report"])
    joined = pd.concat(frames)
    return joined[~joined.index.duplicated(keep="last")].sort_index()
