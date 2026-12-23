"""Bank loans 90 days or more overdue, as a share of each portfolio: the CMF's monthly workbook "Indicador de morosidad
de 90 días o más individual del Sistema Bancario" (one a month, bank by bank, with the banking system's row).

- Files: one workbook a month, linked from LISTING (the page sets a <base href>, which the links are relative to). Each
  link's aria-label names the month ("Descargar Octubre 2026 (xlsx, ...)"). The workbook names it too, in its title
  ("... AL MES DE OCTUBRE DE 2026"), and the title is what dates the figures.
- Sheet "Mora 90 Indiv": the share of loans 90 days or more overdue, in %, by institution. The columns are found by
  their headers: all loans (at amortized cost and fair value), commercial loans, loans to persons and, under persons,
  consumer and housing loans. The row "Sistema Bancario" is the banking system ("individual": banks' operations in
  Chile, not consolidated with subsidiaries abroad).
- Checks: shares between 0 and 30%, and the persons' share between the consumer and housing shares it averages.
"""

from __future__ import annotations

import io
import re
from urllib.parse import urljoin

import pandas as pd

from chilelatido.calendar import MONTHS, _fold

LISTING = ("https://www.cmfchile.cl/cmf/estadisticas/Estadisticas-Bancos-Instituciones-Financieras/"
           "Reportes-Financieros-Mensuales/Indicador-de-morosidad-de-90-dias-o-mas-individual-del-Sistema-Bancario/")
WORKBOOK = re.compile(r"articles-\d+_recurso_1\.xlsx(?:\?ts=\d+)?")
LABEL = re.compile(r"Descargar\s+([A-Za-záéíóúÁÉÍÓÚ]+)\s+(\d{4})")
TITLE = re.compile(r"AL MES DE\s+([A-ZÁÉÍÓÚa-záéíóú]+)\s+DE\s+(\d{4})", re.IGNORECASE)
COLUMNS = ["total", "commercial", "persons", "consumer", "housing"]
FORMAT = 3  # bump when the reader changes: every workbook is read again
# The first month read: earlier workbooks use other layouts (2016 to 2021), and June 2021's system row repeats one
# value for persons, consumer and housing loans, an error in that file.
FIRST = pd.Timestamp("2022-01-01")


def _month(name: str, year: str) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(int(year), MONTHS.index(_fold(name)) + 1, 1)
    except ValueError:
        return None


def workbook_links(html: str, page: str = LISTING) -> dict[pd.Timestamp, str]:
    """Month -> workbook address, from the listing page (newest link for a month wins)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    base = soup.find("base", href=True)
    root = urljoin(page, base["href"]) if base else page
    out = {}
    for a in soup.find_all("a", href=WORKBOOK):
        found = LABEL.search(" ".join((a.get("aria-label") or a.get("title") or a.get_text(" ")).split()))
        month = _month(*found.groups()) if found else None
        if month is not None:
            out.setdefault(month, urljoin(root, a["href"]))
    return dict(sorted(out.items()))


def read_workbook(data: bytes) -> tuple[pd.Timestamp, dict]:
    """(month, shares in % for the banking system) from one workbook. Raises ValueError when it does not read."""
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheet = book["Mora 90 Indiv"] if "Mora 90 Indiv" in book.sheetnames else book[book.sheetnames[0]]
    rows = [["" if v is None else v for v in row] for row in sheet.iter_rows(values_only=True)]
    month = None
    for row in rows[:8]:
        for cell in row:
            found = TITLE.search(str(cell))
            if found:
                month = _month(*found.groups())
    if month is None:
        raise ValueError("no month in the workbook's title")

    def column(label: str, start: int = 0) -> int:
        for row in rows[:14]:
            for j, cell in enumerate(row):
                if j >= start and _fold(str(cell)).startswith(_fold(label)):
                    return j
        raise ValueError(f"no column headed {label!r}")

    share_block = column("Cartera con morosidad de 90 días o más")  # the first block is in %, the second in MM$
    cols = {"total": column("Colocaciones", share_block), "commercial": column("Comerciales"),
            "persons": column("Personas"), "consumer": column("Consumo"), "housing": column("Vivienda")}
    if len(set(cols.values())) != len(cols):  # an older layout whose headers match more than one way
        raise ValueError(f"columns not told apart: {cols}")
    system = next((row for row in rows if any(_fold(str(c)) == "sistema bancario" for c in row)), None)
    if system is None:
        raise ValueError("no row for the banking system")
    values = {}
    for key, j in cols.items():
        try:
            values[key] = float(system[j])
        except (TypeError, ValueError):
            raise ValueError(f"no number for {key} in the banking system's row") from None
    check(values)
    return month, values


def check(values: dict) -> None:
    if any(not 0 <= values[k] <= 30 for k in COLUMNS):
        raise ValueError(f"a share out of range: {values}")
    low, high = sorted((values["consumer"], values["housing"]))
    if not low - 1e-6 <= values["persons"] <= high + 1e-6:
        raise ValueError(f"the persons' share is not between the consumer and housing shares: {values}")
