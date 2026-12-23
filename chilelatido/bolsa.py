"""The IPSA's official daily close, from the Santiago exchange's daily bulletin.

The Bolsa de Santiago (part of nuam), which owns the IPSA, publishes after each trading day a bulletin, "Resumen de
Mercado", as a PDF at ``BULLETIN`` (ibdDDMMYY.pdf). Its first page is dated in its header ("MARTES 22 DE DICIEMBRE DE
2026 (EMITIDO A LAS 18:23 HORAS.)") and lists the index tables with the IPSA's close and daily change in percent:
"MSCI IPSA 10.514,02 0,12 ..." since MSCI took over the index's calculation on September 1, 2026, "SP IPSA 4.157,12
1,13 ..." under S&P Dow Jones Indices before. Bulletins are at this address from at least December 2020; a day without
trading has no bulletin (HTTP 404).

findic.cl, which the site read before, gives the same closes to the cent (November 23, 2026: 10,449.62 in both), and
the official close where a bulletin printed a provisional one (see ``reconcile``); its documentation names the Banco
Central as its source until August 31, 2026 and no source after.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date

BULLETIN = "https://cibe.bolsadesantiago.com/Documentos/EstadisticasyPublicaciones/Boletines%20Burstiles/ibd{day:%d%m%y}.pdf"
SOURCE = "Bolsa de Santiago"
MONTHS = {"ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6, "JULIO": 7, "AGOSTO": 8,
          "SEPTIEMBRE": 9, "SETIEMBRE": 9, "OCTUBRE": 10, "NOVIEMBRE": 11, "DICIEMBRE": 12}
# The header's date and the IPSA's row: its name (MSCI since September 2026, S&P before), the close and the daily change.
_DATE = re.compile(r"(?:LUNES|MARTES|MI[ÉE]RCOLES|JUEVES|VIERNES|S[ÁA]BADO|DOMINGO)\s+(\d{1,2})\s+DE\s+([A-ZÁÉÍÓÚ]+)\s+DE\s+"
                   r"(\d{4})")
_IPSA = re.compile(r"(?<![A-Z])(?:MSCI|S&P/CLX|S&P|SP)\s+IPSA\s+(\d{1,3}(?:\.\d{3})*,\d{2})\s+(-?\d{1,3},\d{2})")
PLAUSIBLE = (1_000.0, 100_000.0)  # the IPSA has been between about 3,000 and 12,000 since 2020


@dataclass(frozen=True)
class Close:
    day: date
    value: float
    change: float  # the bulletin's daily change, percent


def bulletin_url(day: date) -> str:
    return BULLETIN.format(day=day)


def number(text: str) -> float:
    """'10.514,02' -> 10514.02; '-3,31' -> -3.31."""
    return float(text.replace(".", "").replace(",", "."))


def parse_text(text: str) -> Close:
    """The bulletin's date and the IPSA's close from the text of its first page. Raises ValueError when the date or the
    close is missing, implausible or ambiguous (two different closes)."""
    header = _DATE.search(text)
    if header is None:
        raise ValueError("no date in the bulletin's header")
    month = MONTHS.get(header.group(2).upper())
    if month is None:
        raise ValueError(f"unknown month {header.group(2)!r}")
    day = date(int(header.group(3)), month, int(header.group(1)))
    found = {(number(m.group(1)), number(m.group(2))) for m in _IPSA.finditer(text)}
    if not found:
        raise ValueError(f"no IPSA close in the bulletin of {day}")
    if len({value for value, _ in found}) > 1:
        raise ValueError(f"several IPSA closes in the bulletin of {day}: {sorted(found)}")
    value, change = sorted(found)[0]
    if not PLAUSIBLE[0] <= value <= PLAUSIBLE[1]:
        raise ValueError(f"implausible IPSA close {value} in the bulletin of {day}")
    return Close(day, value, change)


def first_page_text(data: bytes, pages: int = 2) -> str:
    """The text of the bulletin's first pages (the index tables are on the first), in pypdf's layout mode, which keeps
    each table row on one line, as chilelatido.web's summaries do."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    texts = []
    for page in reader.pages[:pages]:
        try:
            texts.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:  # noqa: BLE001 - some pages only extract in the default mode
            texts.append(page.extract_text() or "")
    return "\n".join(texts)


def parse_bulletin(data: bytes, day: date | None = None) -> Close:
    """The IPSA's close from a bulletin PDF; with ``day``, refuses a bulletin dated another day."""
    if data[:5] != b"%PDF-":
        raise ValueError("not a PDF")
    close = parse_text(first_page_text(data))
    if day is not None and close.day != day:
        raise ValueError(f"the bulletin for {day} is dated {close.day}")
    return close


def change_gaps(closes, changes, skipped: set | None = None, tolerance: float = 0.02):
    """Days whose reported daily change differs from the change between their close and the previous trading day's by
    more than ``tolerance`` points. ``closes`` and ``changes`` are Series indexed by date; a pair is compared only when
    every weekday between the two dates is known to have had no bulletin (``skipped``), so a day not read yet never
    passes for the previous trading day."""
    import pandas as pd

    skipped = {pd.Timestamp(d) for d in (skipped or set())}
    out = {}
    dates = list(closes.index)
    for before, after in zip(dates, dates[1:]):
        between = pd.bdate_range(before + pd.Timedelta(days=1), after - pd.Timedelta(days=1))
        if any(d not in skipped for d in between):
            continue
        implied = (closes[after] / closes[before] - 1) * 100
        reported = changes.get(after)
        if reported is not None and abs(implied - reported) > tolerance:
            out[after] = (round(float(implied), 3), float(reported))
    return out


def reconcile(closes, changes, tolerance: float = 0.0001):
    """Correct closes that the next bulletin shows were provisional. Now and then a bulletin prints the IPSA before its
    official close (September 14, 2026: 11,272.10 against an official 11,342.39); the next day's bulletin prints its
    change against the official close. Where a day's printed change does not match the close of the weekday before it
    (by more than ``tolerance``, 0.01%, while the two-decimal change is good to about 0.005%), that close is replaced
    by the one the change implies, which is within about 0.005% of the official close. The implied close comes from
    the next day's printed close and change, which belong together even when that close is itself provisional (its
    change is against the official close before it). Days apart by more than a weekday are left alone: a missing
    bulletin may be a holiday or a trading day. Returns the closes and {day: (printed, corrected)}."""
    import pandas as pd

    fixed = closes.copy().astype(float)
    corrected = {}
    dates = list(fixed.index)
    for before, after in zip(dates, dates[1:]):
        if len(pd.bdate_range(before, after)) != 2:
            continue
        change = changes.get(after) if changes is not None else None
        if change is None or change != change:
            continue
        implied = float(closes[after]) / (1 + float(change) / 100)
        if abs(implied / float(closes[before]) - 1) > tolerance:
            corrected[before] = (float(closes[before]), round(implied, 2))
            fixed[before] = round(implied, 2)
    return fixed, corrected
