"""Languages and formats: every number, date and phrase on the site goes through F."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from chilelatido import metrics

# The published site (GitHub Pages). Canonical links, the sitemap and the calendar file point here.
SITE = "https://hridaykarnani.github.io/Latido/"

DASH = "–"
MINUS = "−"


def _ok(value) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


@dataclass(frozen=True)
class Lang:
    code: str
    months: tuple[str, ...]
    days: tuple[str, ...]
    decimal: str
    group: str


ES = Lang("es", ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"),
          ("lun", "mar", "mié", "jue", "vie", "sáb", "dom"), ",", ".")
EN = Lang("en", tuple(metrics.MONTHS), ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), ".", ",")
QUARTERS_ES = {1: "1er", 2: "2º", 3: "3er", 4: "4º"}
MONTHS_FULL = {
    "es": ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
           "diciembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December"),
}
DAYS_FULL = {
    "es": ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}


class F:
    """Formats numbers, dates and phrases in one language."""

    def __init__(self, lang: Lang, today=None):
        self.lang = lang
        self.es = lang.code == "es"
        self.today = today  # dates in this year drop the year where space is short

    def t(self, es: str, en: str) -> str:
        return es if self.es else en

    # numbers
    def num(self, value, decimals: int = 1, signed: bool = False) -> str:
        if not _ok(value):
            return DASH
        text = f"{abs(value):,.{decimals}f}"
        if self.es:
            text = text.translate(str.maketrans({",": ".", ".": ","}))
        if text.strip("0.,") == "":
            return text  # zero: no sign
        if value < 0:
            return MINUS + text
        return ("+" if signed else "") + text

    def pct(self, value, decimals: int = 1, signed: bool = False) -> str:
        return DASH if not _ok(value) else self.num(value, decimals, signed) + "%"

    def pp(self, value, decimals: int = 1) -> str:
        if not _ok(value):
            return DASH
        text = self.num(value, decimals, signed=True)
        return self.t("sin cambio", "unchanged") if text.strip("+0.,") == "" else text + " pp"

    def bp(self, value) -> str:
        if not _ok(value):
            return DASH
        text = self.num(value, 0, signed=True)
        return self.t("sin cambio", "unchanged") if text.strip("+0.,") == "" else text + self.t(" pb", " bp")

    def updown(self, value, decimals: int = 1) -> str:
        """'up 1.5 points' / 'un alza de 1,5 puntos', or 'unchanged'."""
        if not _ok(value):
            return DASH
        text = self.num(abs(value), decimals)
        if text.strip("0.,") == "":
            return self.t("sin cambio", "unchanged")
        if self.es:
            return f"{'un alza' if value > 0 else 'una baja'} de {text} puntos"
        return f"{'up' if value > 0 else 'down'} {text} points"

    def higher_lower(self, value, decimals: int = 1) -> str:
        """'1.0% lower than' / '1,0% menor que'."""
        if not _ok(value):
            return DASH
        size = self.pct(abs(value), decimals)
        if self.es:
            return f"{size} {'mayor' if value >= 0 else 'menor'} que"
        return f"{size} {'higher' if value >= 0 else 'lower'} than"

    # dates
    def period(self, when, frequency: str) -> str:
        if when is None:
            return DASH
        month = self.lang.months[when.month - 1]
        if frequency == "QUARTERLY":
            q = (when.month - 1) // 3 + 1
            return f"{QUARTERS_ES[q]} trim. {when.year}" if self.es else f"Q{q} {when.year}"
        if frequency == "MONTHLY":
            return f"{month} {when.year}"
        if frequency == "ANNUAL":
            return str(when.year)
        return f"{when.day} {month} {when.year}" if self.es else f"{month} {when.day}, {when.year}"

    def day(self, when) -> str:
        return self.period(when, "DAILY")

    def month_name(self, when) -> str:
        """The month's full name: 'octubre', 'October'."""
        return MONTHS_FULL[self.lang.code][when.month - 1]

    def long_day(self, when, weekday: bool = True, year: bool = True) -> str:
        """'miércoles 23 de diciembre de 2026' / 'Wednesday, December 23, 2026' (a dateline)."""
        if when is None:
            return DASH
        when = pd.Timestamp(when)
        name, month = DAYS_FULL[self.lang.code][when.weekday()], self.month_name(when)
        if self.es:
            text = f"{when.day} de {month}" + (f" de {when.year}" if year else "")
            return f"{name} {text}" if weekday else text
        text = f"{month} {when.day}" + (f", {when.year}" if year else "")
        return f"{name}, {text}" if weekday else text

    def short_day(self, when) -> str:
        """'7 dic' ('Dec 7') in the current year, '7 dic 2025' otherwise."""
        if when is None:
            return DASH
        when = pd.Timestamp(when)
        month = self.lang.months[when.month - 1]
        if self.today is not None and when.year == self.today.year:
            return f"{when.day} {month}" if self.es else f"{month} {when.day}"
        return self.day(when)

    def short_period(self, when, frequency: str) -> str:
        """Comparison period: 'Oct', 'Q2' ('oct', '2º trim.')."""
        if when is None:
            return DASH
        full = self.period(when, frequency)
        return full.rsplit(" ", 1)[0] if frequency in ("MONTHLY", "QUARTERLY") else full

    def rolling_quarter(self, when) -> str:
        """ENE rates are three-month averages dated by their last month: 2026-10 is Aug-Oct 2026."""
        if when is None:
            return DASH
        start = when - pd.DateOffset(months=2)
        a, b = self.lang.months[start.month - 1], self.lang.months[when.month - 1]
        if start.year == when.year:
            return f"{a}–{b} {when.year}"
        return f"{a} {start.year}–{b} {when.year}"

    def since(self, label: str) -> str:
        """'from Oct' / 'vs. oct'."""
        return f"vs. {label}" if self.es else f"from {label}"


def last(series: pd.Series | None):
    if series is None:
        return None, float("nan")
    clean = series.dropna()
    if clean.empty:
        return None, float("nan")
    return clean.index[-1], float(clean.iloc[-1])
