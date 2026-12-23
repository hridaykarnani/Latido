"""Chile's structural balance: the budget office's (Dirección de Presupuestos, Dipres) yearly workbooks on the
cyclically adjusted balance (Indicador del Balance Cíclicamente Ajustado, BCA).

After each year closes, Dipres publishes on its BCA page (``PAGE``) the closing estimate of the structural balance
with two workbooks, "Cuadros del Indicador BCA <year>" and "Gráficos Indicador BCA <year>". The second's sheet "BE"
("BE Histórico Cierre Ejercicio (Medidas Comité)") has one column per year since 2001 and, as % of each year's GDP:
accrual-basis revenue, the cyclical adjustments to revenue, structural revenue, committed spending, the actual
(accrual) balance and the structural balance. Each year is the closing estimate under the methodology and national
accounts of its time (bases 2003, 2008, 2013 and 2018), so the history is the official record, not one re-estimate.

In the 2025 workbook the 2025 actual balance is -2.80% of GDP and the structural one -3.67%, as in table C II.14 of
"Cuadros del Indicador BCA 2025". ``read_workbook`` refuses a sheet whose balances do not equal revenue minus spending.
"""

from __future__ import annotations

import io
import re
import unicodedata
from urllib.parse import urljoin

import pandas as pd

PAGE = "https://www.dipres.gob.cl/598/w3-propertyvalue-22011.html"
# The newest workbook known when this was written, read when the page cannot be read or links none.
FALLBACK = {2025: "https://www.dipres.gob.cl/598/articles-413372_doc_xls.xlsx"}
SHEET = "BE"
FIRST_YEAR = 2001
# Row label in the sheet's first column -> column of the output.
ROWS = {
    "BALANCE ESTRUCTURAL": "structural",
    "BALANCE DEVENGADO": "actual",
    "INGRESOS BASE DEVENGADO": "revenue",
    "INGRESOS ESTRUCTURALES": "structural_revenue",
    "GASTO COMPROMETIDO": "spending",
}
COLUMNS = list(ROWS.values())
TOLERANCE = 0.05  # points of GDP: a balance must equal its revenue minus spending within this
_TITLE = re.compile(r"gr[aá]ficos?\b.{0,40}?\bBCA\b\D{0,12}((?:19|20)\d{2})", re.I | re.S)
_WORKBOOK = re.compile(r"\.xlsx?(?:$|[?#])", re.I)


def _plain(text) -> str:
    """Upper case, no accents, single spaces: 'Balance  devengado ' -> 'BALANCE DEVENGADO'."""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.split()).upper()


def workbook_links(html: str, base: str = PAGE) -> list[tuple[int, str]]:
    """The "Gráficos Indicador BCA <year>" workbooks the BCA page links to, newest year first. The title is read from
    the link's text or its title attribute; only a link whose text names no year (an icon, "Descargar") is read by
    the text of the element around it, so a titled link never borrows a neighbor's title."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    found: dict[int, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not _WORKBOOK.search(href):
            continue
        own = a.get_text(" ", strip=True)
        texts = [own, a.get("title", "")]
        if a.parent is not None and not re.search(r"(?:19|20)\d{2}", own):
            texts.append(a.parent.get_text(" ", strip=True)[:240])
        for text in texts:
            match = _TITLE.search(" ".join(str(text).split()))
            if match:
                found.setdefault(int(match.group(1)), urljoin(base, href))
                break
    return sorted(found.items(), reverse=True)


def _year(value) -> int | None:
    try:
        number = float(str(value).strip())
    except ValueError:
        return None
    if number != number or number != int(number) or not 1990 <= number <= 2100:
        return None
    return int(number)


def read_workbook(data: bytes) -> pd.DataFrame:
    """Sheet BE as a frame indexed by year with the columns of ``ROWS`` (% of GDP). Raises ValueError if the sheet,
    its row of years or one of the rows is missing, or if the balances do not add up."""
    try:
        sheet = pd.read_excel(io.BytesIO(data), sheet_name=SHEET, header=None)
    except ValueError as exc:  # no such sheet, or not a workbook
        raise ValueError(f"no sheet {SHEET!r}: {exc}") from None
    columns: dict[int, int] = {}
    for _, row in sheet.iterrows():
        years = {j: _year(v) for j, v in row.items()}
        years = {j: y for j, y in years.items() if y is not None}
        if len(years) >= 10 and FIRST_YEAR in years.values():
            columns = years
            break
    if not columns:
        raise ValueError(f"no row of years from {FIRST_YEAR} in sheet {SHEET!r}")
    rows: dict[str, int] = {}
    for i, label in sheet.iloc[:, 0].items():
        name = ROWS.get(_plain(label))
        if name is not None and name not in rows:
            rows[name] = i
    missing = [label for label, name in ROWS.items() if name not in rows]
    if missing:
        raise ValueError(f"sheet {SHEET!r} lacks the rows {missing}")
    out = pd.DataFrame(
        {name: pd.to_numeric(pd.Series([sheet.iat[i, j] for j in columns]), errors="coerce").to_numpy()
         for name, i in rows.items()},
        index=pd.Index(list(columns.values()), name="year"),
    )[COLUMNS]
    out = out.dropna(subset=["structural", "actual"]).sort_index()
    check(out)
    return out


def check(frame: pd.DataFrame) -> None:
    """Refuse values that cannot be shares of GDP and balances that are not revenue minus spending."""
    if frame.empty or frame.index.min() > FIRST_YEAR or len(frame) < 20:
        raise ValueError(f"expected every year since {FIRST_YEAR}, got {list(frame.index)}")
    if frame.index.duplicated().any():
        raise ValueError("a year appears twice")
    if (frame.abs() > 60).any().any():
        raise ValueError("a value is not a plausible share of GDP")
    gaps = {
        "actual": (frame["revenue"] - frame["spending"] - frame["actual"]).abs(),
        "structural": (frame["structural_revenue"] - frame["spending"] - frame["structural"]).abs(),
    }
    for name, gap in gaps.items():
        bad = gap[gap > TOLERANCE]
        if len(bad):
            raise ValueError(f"the {name} balance is not revenue minus spending in {list(bad.index)}")
