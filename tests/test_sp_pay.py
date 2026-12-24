"""The contributors' taxable pay (chilelatido.sp.read_pay). The workbook is synthetic: remuneracion.xls's layout
(inspected on December 24, 2026) with made-up numbers."""

import io

import pandas as pd
import pytest

from chilelatido.sp import read_pay

GROUPS = ["Mes", "Contrato Indefinido", None, None, None, "Contrato Plazo Fijo, para una Obra, Servicio o Trabajo "
          "determinado", None, None, None, "Trabajadoras de Casa Particular", None, None, None, "Total", None, None,
          "Total informado"]
SEXES = [None] + ["Hombres", "Mujeres", "Sin información de sexo", "Total"] * 3 + ["Hombres", "Mujeres",
                                                                                   "Sin información de sexo"]


def sheet(title: str, months: list[str], total: float, zero_first: bool = False) -> pd.DataFrame:
    rows = [[title] + [None] * 16, ["(en pesos de cada mes)"] + [None] * 16, [None] * 17, GROUPS, SEXES]
    for k, month in enumerate(months):
        value = total * (1 + 0.005 * k)
        row = [pd.Timestamp(month), value * 1.1, value * 0.9, 0, value * 1.05, value * 0.7, value * 0.6, 0, value * 0.65,
               None, None, None, None, value * 1.08, value * 0.88, 0, value]
        if zero_first and k == 0:
            row = [pd.Timestamp(month)] + [0] * 8 + [None] * 4 + [0] * 4
        rows.append(row)
    rows.append(["(1) El promedio corresponde a la suma de las remuneraciones"] + [None] * 16)
    return pd.DataFrame(rows)


def workbook(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer) as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False, header=False)
    return buffer.getvalue()


MONTHS = [f"2025-{m:02d}-01" for m in range(1, 13)] + [f"2026-{m:02d}-01" for m in range(1, 6)]


def test_average_and_median_by_contract_and_sex():
    data = workbook({
        "promedio": sheet("Remuneración imponible promedio de los cotizantes por tipo de contrato y sexo", MONTHS,
                          1_300_000, zero_first=True),
        "promedio_sin_benef_Ley21227": sheet("Remuneración imponible promedio ... excluyendo", MONTHS[:3], 900_000),
        "mediana": sheet("Remuneración imponible mediana de los cotizantes por tipo de contrato y sexo", MONTHS, 950_000),
    })
    pay = read_pay(data)
    assert pay.index[0] == pd.Timestamp("2025-01-01") and pay.index[-1] == pd.Timestamp("2026-05-01")
    assert pd.isna(pay.loc["2025-01-01", "avg_total"])  # zeros are months without data
    assert pay.loc["2026-05-01", "med_total"] == pytest.approx(950_000 * 1.08)
    assert pay.loc["2026-05-01", "avg_women"] == pytest.approx(1_300_000 * 1.08 * 0.88)
    assert pay.loc["2026-05-01", "med_plazo_fijo"] == pytest.approx(950_000 * 1.08 * 0.65)
    assert set(pay.columns) >= {"avg_indefinido", "med_casa_particular", "med_men"}


def test_a_missing_sheet_or_a_median_above_the_average_is_refused():
    with pytest.raises(ValueError, match="mediana"):
        read_pay(workbook({"promedio": sheet("x", MONTHS, 1_300_000)}))
    with pytest.raises(ValueError, match="median is not below"):
        read_pay(workbook({"promedio": sheet("x", MONTHS, 900_000), "mediana": sheet("y", MONTHS, 1_000_000)}))


def test_a_value_out_of_range_is_refused():
    with pytest.raises(ValueError, match="pesos"):
        read_pay(workbook({"promedio": sheet("x", MONTHS, 1_300_000), "mediana": sheet("y", MONTHS, 9_500)}))
