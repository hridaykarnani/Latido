"""Formal jobs from the Superintendencia de Pensiones: contributors to the unemployment insurance.

The SP's "Series estadísticas Seguro de Cesantía" (centro de estadísticas, menu Cotizantes)
publishes two spreadsheets that matter here:

- total_cotizantes_por_mes.xls: one sheet, "Período (mes-año)" and "Total Cotizantes", one
  row per month of accrual since November 2002, footnotes below.
- cotizantes.xls: contributors by contract type and sex. Row 2 names the groups (Contrato
  Indefinido, Contrato Plazo Fijo..., Trabajadoras de Casa Particular, Total, Total
  informado); each group has Hombres, Mujeres, Sin información de sexo and Total.

Contributors are private-sector employees with a contract: the public sector and the
self-employed are not covered. Recent months can be revised as late contributions are
credited.
"""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

BASE = "https://www.spensiones.cl/inf_estadistica/series_sc/"
TOTAL_URL = BASE + "total_cotizantes_por_mes.xls"
BY_CONTRACT_URL = BASE + "cotizantes.xls"
# Accepted claims for unemployment-insurance benefits ("Solicitudes de pago de una prestación por cesantía aceptadas
# en el mes", Beneficiarios menu). The older solicitudes_aceptadas_por_mes.xls stopped in August 2020.
CLAIMS_URL = BASE + "solicitudes1.xlsx"
# The statutory trigger for two extra payments from the Fondo de Cesantía Solidario (art. 25, Ley 19.728): INE's
# unemployment rate against its average of the last four years plus one point (series in force since February 2020).
TRIGGER_URL = BASE + "desempleo_4anios-nueva_serie.xls"

# In cotizantes.xls, the column holding each group's total, and a word its header must contain.
CONTRACT_COLUMNS = {
    "indefinido": (4, "indefinido"),
    "plazo_fijo": (8, "plazo fijo"),
    "casa_particular": (12, "casa particular"),
    "total": (16, "total informado"),
}


def _sheet(data: bytes) -> pd.DataFrame:
    return pd.read_excel(io.BytesIO(data), sheet_name=0, header=None)


def _months(frame: pd.DataFrame) -> pd.Series:
    """Rows whose first cell is a date (Excel stores the months as dates): headers and footnotes fall out."""
    cells = frame.iloc[:, 0].map(lambda v: v if isinstance(v, (datetime, pd.Timestamp)) else pd.NaT)
    return pd.to_datetime(cells, errors="coerce")


def read_total(data: bytes) -> pd.Series:
    """Total contributors per month of accrual."""
    frame = _sheet(data)
    header = " ".join(str(v) for v in frame.iloc[:4].to_numpy().ravel() if pd.notna(v)).lower()
    if "total cotizantes" not in header:
        raise ValueError("total_cotizantes_por_mes.xls: header 'Total Cotizantes' not found")
    months = _months(frame)
    values = pd.to_numeric(frame.iloc[:, 1], errors="coerce")
    keep = months.notna() & values.notna()
    series = pd.Series(values[keep].to_numpy(), index=months[keep].dt.to_period("M").dt.to_timestamp(), name="total")
    return series[~series.index.duplicated(keep="last")].sort_index()


def read_by_contract(data: bytes) -> pd.DataFrame:
    """Contributors per month by contract type (indefinido, plazo_fijo, casa_particular) and the total."""
    frame = _sheet(data)
    groups = frame.iloc[2].ffill()
    for name, (column, word) in CONTRACT_COLUMNS.items():
        label = str(groups.iloc[column]).lower() if column < len(groups) else ""
        if word not in label:
            raise ValueError(f"cotizantes.xls: column {column} should be under {word!r}, found {label!r}")
    months = _months(frame)
    out = pd.DataFrame({name: pd.to_numeric(frame.iloc[:, column], errors="coerce")
                        for name, (column, _) in CONTRACT_COLUMNS.items()})
    out.index = months.dt.to_period("M").dt.to_timestamp()
    out = out[months.notna().to_numpy() & out["total"].notna().to_numpy()]
    out.index.name = "month"
    return out[~out.index.duplicated(keep="last")].sort_index()


def combine(total: pd.Series, by_contract: pd.DataFrame) -> pd.DataFrame:
    """One table: the total series, and contract types where the second file has them."""
    out = by_contract.drop(columns="total").join(total.rename("total"), how="outer")
    out.index.name = "month"
    return out[["total", "indefinido", "plazo_fijo", "casa_particular"]]


def read_claims(data: bytes) -> pd.Series:
    """Accepted claims per month, all contract types and both sexes: the "Total" column of the first sheet of
    solicitudes1.xlsx, whose header row starts with "Mes"."""
    frame = _sheet(data)
    title = " ".join(str(v) for v in frame.iloc[:2].to_numpy().ravel() if pd.notna(v)).lower()
    if "solicitudes" not in title:
        raise ValueError("solicitudes1.xlsx: the title does not mention solicitudes")
    header = next((i for i in range(min(10, len(frame))) if str(frame.iloc[i, 0]).strip().lower() == "mes"), None)
    if header is None:
        raise ValueError("solicitudes1.xlsx: no header row starting with 'Mes'")
    totals = [j for j, v in enumerate(frame.iloc[header]) if isinstance(v, str) and v.strip().lower() == "total"]
    if len(totals) != 1:
        raise ValueError(f"solicitudes1.xlsx: expected one 'Total' column, found {len(totals)}")
    months = _months(frame)
    values = pd.to_numeric(frame.iloc[:, totals[0]], errors="coerce")
    keep = months.notna() & values.notna()
    keep.iloc[: header + 1] = False
    series = pd.Series(values[keep].to_numpy(), index=months[keep].dt.to_period("M").dt.to_timestamp(), name="claims")
    return series[~series.index.duplicated(keep="last")].sort_index()


def read_trigger(data: bytes) -> pd.DataFrame:
    """The extra-payments trigger by quarter: INE's unemployment rate, its average over the last four years, the
    activation rate (that average plus one point) and whether the payments are activated. The sheet dates each row by
    the month of INE's report; the quarter ends the month before, which is how the site dates quarters."""
    frame = _sheet(data)
    header = next((i for i in range(min(10, len(frame)))
                   if any("activaci" in str(v).lower() for v in frame.iloc[i])), None)
    if header is None:
        raise ValueError("desempleo_4anios: no header row with 'activación'")
    labels = [str(v).lower() for v in frame.iloc[header]]

    def column(*words):
        found = [j for j, label in enumerate(labels) if all(w in label for w in words)]
        if len(found) != 1:
            raise ValueError(f"desempleo_4anios: expected one column with {words}, found {len(found)}")
        return found[0]

    rate, average, threshold, note = (column("tasa de desempleo", "encuesta"), column("promedio"),
                                      column("activaci"), column("observaci"))
    months = _months(frame)
    out = pd.DataFrame({
        "rate": pd.to_numeric(frame.iloc[:, rate], errors="coerce"),
        "average_4y": pd.to_numeric(frame.iloc[:, average], errors="coerce"),
        "threshold": pd.to_numeric(frame.iloc[:, threshold], errors="coerce"),
        "activated": frame.iloc[:, note].astype(str).str.lower().str.contains("se activan") &
                     ~frame.iloc[:, note].astype(str).str.lower().str.contains("no se activan"),
    })
    out.index = (months - pd.DateOffset(months=1)).dt.to_period("M").dt.to_timestamp()
    keep = months.notna().to_numpy() & out["rate"].notna().to_numpy() & out["threshold"].notna().to_numpy()
    out = out[keep]
    if not ((out["threshold"] - out["average_4y"]).round(6) == 1).all():
        raise ValueError("desempleo_4anios: the activation rate is not the four-year average plus one point")
    out.index.name = "month"
    return out[~out.index.duplicated(keep="last")].sort_index()

