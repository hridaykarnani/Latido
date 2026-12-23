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


# ---------------------------------------------------------------- projections in the quarterly public finance report

IFP_PAGE = "https://www.dipres.gob.cl/598/w3-propertyvalue-24862.html"
_ARTICLE = re.compile(r"articles-(\d+)_", re.I)
_REPORT = re.compile(r"\bIFP\s*([1-4])\s*T\s*(\d{2})\b", re.I)
_BALANCE_TITLE = re.compile(r"BALANCE CICLICAMENTE AJUSTADO DEL GOBIERNO CENTRAL TOTAL (\d{4})")
_DEBT_TITLE = re.compile(r"STOCK DE DEUDA BRUTA (\d{4})\s*[-–]\s*(\d{4})")
PROJECTION_COLUMNS = ["report", "year", "measure", "value", "kind", "url"]


def ifp_workbooks(html: str, base: str = IFP_PAGE) -> list[tuple[int, str]]:
    """The "Cuadros Consolidados" workbooks of the quarterly public finance reports (IFP) the page links to, newest
    first (by the article number in their address, which grows with each report)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    found: dict[int, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        article = _ARTICLE.search(href)
        if article and _WORKBOOK.search(href) and _plain(a.get_text(" ", strip=True)).startswith("CUADROS CONSOLIDADOS"):
            found.setdefault(int(article.group(1)), urljoin(base, href))
    return sorted(found.items(), reverse=True)


def report_name(sheets: dict[str, pd.DataFrame]) -> str:
    """The report a workbook belongs to: the latest "IFP nTyy" it mentions (its tables compare with the one before)."""
    seen = set()
    for frame in sheets.values():
        for value in frame.to_numpy().ravel():
            if isinstance(value, str):
                seen.update((int(y), int(q)) for q, y in _REPORT.findall(value))
    if not seen:
        raise ValueError("no IFP named in the workbook")
    year, quarter = max(seen)
    return f"IFP {quarter}T{year:02d}"


def _title(frame: pd.DataFrame, rows: int = 4) -> str:
    return " ".join(_plain(v) for v in frame.iloc[:rows, :2].to_numpy().ravel() if isinstance(v, str))


def _gdp_column(frame: pd.DataFrame) -> tuple[int, int] | tuple[None, None]:
    """The row and column of the header "% del PIB" (not the unit line under the title, which also says it)."""
    for i, row in frame.head(8).iterrows():
        for j, value in row.items():
            if isinstance(value, str) and _plain(value).startswith("% DEL PIB"):
                return i, j
    return None, None


def _value(frame: pd.DataFrame, i: int, j: int) -> float:
    return float(pd.to_numeric(pd.Series([frame.iat[i, j]]), errors="coerce").iloc[0])


def balance_projections(frame: pd.DataFrame) -> dict | None:
    """From an annex table "Balance cíclicamente ajustado del Gobierno Central total <year>": the year and the actual and
    structural balances, % of GDP, checked against the cyclical adjustment. Raises ValueError when the balances do not
    add up; None for any other table."""
    title = _title(frame)
    match = _BALANCE_TITLE.search(title)
    header, column = _gdp_column(frame)
    if not match or column is None:
        return None
    found: dict[str, float] = {}
    for i in range(header + 1, len(frame)):
        label = " ".join(_plain(v) for v in frame.iloc[i, :column].to_numpy() if isinstance(v, str))
        if "PRIMARIO" in label:
            continue
        name = ("actual" if "BALANCE EFECTIVO" in label else "structural" if "BALANCE CICLICAMENTE AJUSTADO" in label
                else "cyclical" if label.startswith("(2) AJUSTE CICLICO") else None)
        if name and name not in found:
            found[name] = _value(frame, i, column)
    if not {"actual", "structural"} <= found.keys():
        return None
    if "cyclical" in found and abs(found["actual"] - found["cyclical"] - found["structural"]) > TOLERANCE:
        raise ValueError(f"the {match.group(1)} balances do not add up: {found}")
    if any(abs(v) > 30 for v in found.values()):
        raise ValueError(f"implausible balances for {match.group(1)}: {found}")
    return {"year": int(match.group(1)), "actual": found["actual"], "structural": found["structural"]}


def debt_projections(frame: pd.DataFrame) -> dict[int, float] | None:
    """From the table "Stock de deuda bruta <year>-<year>": gross debt by year, % of GDP, in the report's own row (the
    last one named "IFP ..."). None for any other table."""
    title = _title(frame)
    if not _DEBT_TITLE.search(title) or "% DEL PIB" not in title:
        return None
    header, years = None, {}
    for i in range(min(len(frame), 10)):
        found = {j: _year(v) for j, v in frame.iloc[i].items()}
        found = {j: y for j, y in found.items() if y is not None}
        if len(found) >= 3:
            header, years = i, found
            break
    rows = [i for i in range(len(frame)) if isinstance(frame.iat[i, 0], str) and _REPORT.search(frame.iat[i, 0])]
    if header is None or not rows:
        return None
    out = {year: _value(frame, rows[-1], j) for j, year in years.items()}
    out = {y: v for y, v in out.items() if v == v}
    if any(not 0 < v < 150 for v in out.values()):
        raise ValueError(f"implausible gross debt projections: {out}")
    return out


def kind(report: str, year: int) -> str:
    """What a report's figure for ``year`` is: "close" for an earlier year (the first-quarter report has the definitive
    close of the year before), "preliminary" for its own year in a fourth-quarter report (published in the next
    year's first months), "projection" otherwise."""
    quarter, report_year = int(report[-4]), 2000 + int(report[-2:])
    if year < report_year:
        return "close"
    if year == report_year and quarter == 4:
        return "preliminary"
    return "projection"


def read_ifp(data: bytes, url: str = "") -> pd.DataFrame:
    """A report's projections as rows (report, year, measure, value, kind, url): the structural and actual balances of
    each year its annex covers (the current year and, in the third-quarter report, the budget year) and gross debt by
    year. Raises ValueError when the workbook has neither."""
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None)
    report = report_name(sheets)
    rows = []
    for frame in sheets.values():
        balance = balance_projections(frame)
        if balance:
            for measure in ("structural", "actual"):
                rows.append((report, balance["year"], measure, balance[measure], kind(report, balance["year"]), url))
        debt = debt_projections(frame)
        if debt:
            rows += [(report, year, "gross_debt", value, "projection", url) for year, value in debt.items()]
    if not any(r[2] == "structural" for r in rows):
        raise ValueError(f"{report}: no table of the cyclically adjusted balance")
    out = pd.DataFrame(rows, columns=PROJECTION_COLUMNS).drop_duplicates(["report", "year", "measure"], keep="first")
    return out.sort_values(["year", "measure"]).reset_index(drop=True)


def latest_projections(table: pd.DataFrame) -> tuple[str, pd.DataFrame] | tuple[None, None]:
    """The newest report's rows (reports compared by year, then quarter)."""
    if table is None or table.empty:
        return None, None
    order = table["report"].str.extract(r"IFP\s*([1-4])T(\d{2})").astype(int)
    key = order[1] * 10 + order[0]
    newest = table.loc[key.idxmax(), "report"]
    return newest, table[table["report"] == newest]
