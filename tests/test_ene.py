"""Tests for the ENE table readers in chilelatido.ine.

The workbooks are synthetic: they copy the layout of INE's complementarios.xlsx and
informalidad_tasas.xlsx (title rows, a header row starting with "Año", a units row, a "nota"
column beside each value, footnotes below). The levels of the first quarter are INE's for
January-March 2010; every other number is made up.
"""

import io

import pandas as pd
import pytest
from openpyxl import Workbook

from chilelatido.ine import (
    INFORMALITY_COLUMNS,
    UNDERUTILIZATION_COLUMNS,
    LayoutError,
    quarter_end,
    read_moving_quarters,
    underutilization_rates,
)

UNDER_HEADERS = [
    "Fuerza de trabajo (FT)", "Personas ocupadas (O)", "Personas desocupadas (DO)",
    "Personas iniciadoras disponibles (ID)", "Personas ocupados/as que trabajan a tiempo parcial involuntario (TPI)",
    "Personas ocupados/as que buscaron empleo", "Fuerza de trabajo potencial (FTP) [4]",
    "Fuerza de trabajo ampliada (FTA) [5]", "Deseo de trabajar [6]", "Tasa de desocupación ",
    "Tasa de presión laboral [7]", "Tasa de desocupación con iniciadores disponibles (SU1) [8]",
    "Tasa combinada de desocupación y tiempo parcial involuntario (SU2) [9]",
    "Tasa combinada de desocupación y fuerza de trabajo potencial (SU3) [10]",
    "Tasa global de subutilización (SU4) [11]",
]


def levels_row(ft, do, ids, tpi, ftp):
    o = ft - do
    fta = ft + ids + ftp
    rates = [do / ft * 100, (do + 120) / ft * 100, (do + ids) / (ft + ids) * 100, (do + ids + tpi) / (ft + ids) * 100,
             (do + ids + ftp) / fta * 100, (do + ids + tpi + ftp) / fta * 100]
    return [ft, o, do, ids, tpi, 120, ftp, fta, "-"] + rates


def workbook(sheets: dict[str, tuple[list[str], list[list]]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    index = book.create_sheet("índice")
    index.append(["SERIE DE TRIMESTRES MÓVILES: INDICADORES"])
    for name, (headers, rows) in sheets.items():
        sheet = book.create_sheet(name)
        sheet.append(["SERIE DE TRIMESTRES MÓVILES: INDICADORES"])
        sheet.append(["Nacional"])
        sheet.append(["Ambos sexos (AS)"])
        sheet.append([])
        sheet.append([" "])
        header = ["Año", "Trimestre"]
        units = ["", ""]
        for h in headers:
            header += [h, None]
            units += ["nota", "tasa (%)" if "asa" in h else "en miles"]
        sheet.append(header)
        sheet.append(units)
        for year, quarter, values in rows:
            line = [year, quarter]
            for v in values:
                line += ["a" if v == "flag" else None, None if v == "flag" else v]
            sheet.append(line)
        sheet.append([])
        sheet.append(["[10] Indicador SU3 = ((DO + ID + FTP) / FTA) * 100"])
        sheet.append(["a: estimación poco fiable (coeficiente de variación)"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def under_rows():
    return [
        (2010, "Oct - Dic", levels_row(7883.686476900227, 727.4749006842545, 34.38103578330922, 746.343783334217,
                                       1075.6604741766407)),
        (2010, "Nov - Ene", levels_row(7900.0, 700.0, 30.0, 750.0, 1000.0)),
        (2011, "Dic - Feb", levels_row(7950.0, 690.0, 28.0, 740.0, 980.0)),
        (2011, "Ene - Mar", levels_row(8000.0, 680.0, 25.0, 730.0, 970.0)),
    ]


def test_quarter_end_uses_the_middle_month_for_the_year():
    assert quarter_end(2010, "Ene - Mar") == pd.Timestamp("2010-03-01")
    assert quarter_end(2010, "Nov - Ene") == pd.Timestamp("2011-01-01")
    assert quarter_end(2011, "Dic - Feb") == pd.Timestamp("2011-02-01")
    assert quarter_end(2026, "Ago - Oct") == pd.Timestamp("2026-10-01")
    with pytest.raises(LayoutError):
        quarter_end(2026, "Xyz - Abc")


def test_read_underutilization_sheet():
    data = workbook({"AS": (UNDER_HEADERS, under_rows())})
    frame = read_moving_quarters(data, UNDERUTILIZATION_COLUMNS)
    assert list(frame["month"]) == [pd.Timestamp(m) for m in ("2010-12-01", "2011-01-01", "2011-02-01", "2011-03-01")]
    assert frame.loc[0, "labor_force"] == pytest.approx(7883.686476900227)
    assert frame.loc[0, "unemployment_rate"] == pytest.approx(9.227598063619205)
    assert frame.loc[0, "su4"] == pytest.approx(28.729579077257366, abs=1e-9)
    assert "wish_to_work" not in frame.columns
    rebuilt = underutilization_rates(frame)
    for rate in ("unemployment_rate", "su1", "su2", "su3", "su4"):
        assert (rebuilt[rate] - frame[rate]).abs().max() < 1e-9


def test_reader_rejects_a_changed_layout():
    headers = [h for h in UNDER_HEADERS if not h.startswith("Tasa global")]
    rows = [(y, q, v[:-1]) for y, q, v in under_rows()]
    with pytest.raises(LayoutError):
        read_moving_quarters(workbook({"AS": (headers, rows)}), UNDERUTILIZATION_COLUMNS)
    gap = under_rows()
    del gap[1]
    with pytest.raises(LayoutError):
        read_moving_quarters(workbook({"AS": (UNDER_HEADERS, gap)}), UNDERUTILIZATION_COLUMNS)


def test_flagged_values_and_informality_headers_with_line_breaks():
    headers = ["Ambos sexos (formales)", "Ambos sexos (informales)", "Hombres (formales)", "Hombres (informales)",
               "Mujeres (formales)", "Mujeres (informales)", "Ambos sexos\nTasa de ocupación informal\n",
               "Hombres\nTasa de ocupación informal\n", "Mujeres\nTasa de ocupación informal\n"]
    rows = [(2026, "Jul - Sep", [6000, 2400, 3500, 1300, 2500, 1100, 2400 / 8400 * 100, 1300 / 4800 * 100,
                                 1100 / 3600 * 100]),
            (2026, "Ago - Oct", [6050, 2350, 3520, 1280, 2530, 1070, 2350 / 8400 * 100, 1280 / 4800 * 100, "flag"])]
    frame = read_moving_quarters(workbook({"AS": (headers, rows)}), INFORMALITY_COLUMNS)
    assert list(frame.columns) == ["month"] + [key for _, key in INFORMALITY_COLUMNS]
    assert frame["month"].iloc[-1] == pd.Timestamp("2026-10-01")
    assert frame["informality_rate"].iloc[-1] == pytest.approx(2350 / 8400 * 100)
    assert pd.isna(frame["informality_rate_women"].iloc[-1])


INFORMALITY_HEADERS = ["Ambos sexos (formales)", "Ambos sexos (informales)", "Hombres (formales)", "Hombres (informales)",
                       "Mujeres (formales)", "Mujeres (informales)", "Ambos sexos\nTasa de ocupación informal\n",
                       "Hombres\nTasa de ocupación informal\n", "Mujeres\nTasa de ocupación informal\n"]


def informality_rows(formal, informal):
    quarters = ["Sep - Nov", "Oct - Dic", "Nov - Ene", "Dic - Feb", "Ene - Mar", "Feb - Abr", "Mar - May", "Abr - Jun",
                "May - Jul", "Jun - Ago", "Jul - Sep", "Ago - Oct", "Sep - Nov", "Oct - Dic"]
    years = [2025, 2025, 2025, 2026, 2026, 2026, 2026, 2026, 2026, 2026, 2026, 2026, 2026, 2026]
    rows = []
    for i, (year, quarter) in enumerate(zip(years, quarters)):
        fo, inf = formal + i, informal - i / 2
        rows.append((year, quarter, [fo, inf, fo / 2, inf / 2, fo / 2, inf / 2, inf / (fo + inf) * 100, 25.0, 30.0]))
    return rows


def test_regional_informality_reads_every_region(tmp_path):
    import importlib.util
    from pathlib import Path

    from chilelatido.ine import ENE_REGION_SHEETS
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.tracker_panels import informality_by_region

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("pull_ine_ene", root / "scripts" / "pull_ine_ene.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sheets = {"AS": (INFORMALITY_HEADERS, informality_rows(6000, 2500))}
    for i, code in enumerate(ENE_REGION_SHEETS):
        sheets[code] = (INFORMALITY_HEADERS, informality_rows(100 + 10 * i, 40 + i))
    regions = module.regional_informality(workbook(sheets))
    assert regions is not None and list(regions["region"].unique()) == ENE_REGION_SHEETS
    assert regions["month"].max() == "2026-12-01"
    (tmp_path / "ine").mkdir()
    regions.to_csv(tmp_path / "ine" / "ene_informality_regions.csv", index=False)
    table, text = informality_by_region(Data(tmp_path / "series"), F(ES))
    assert table is not None and len(table.rows) == 16
    assert "Arica y Parinacota" in text  # region 0 has the highest synthetic rate
