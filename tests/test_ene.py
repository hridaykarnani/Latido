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


SECTOR_NAMES = ["Agricultura, ganadería, silvicultura y pesca", "Explotación de minas y canteras", "Industrias manufactureras",
                "Suministro de electricidad, gas, vapor y aire acondicionado", "Suministro de agua", "Construcción",
                "Comercio al por mayor y al por menor", "Transporte y almacenamiento",
                "Actividades de alojamiento y de servicio de comidas", "Información y comunicaciones",
                "Actividades financieras y de seguros", "Actividades inmobiliarias",
                "Actividades profesionales, científicas y técnicas", "Actividades de servicios administrativos y de apoyo",
                "Administración pública y defensa", "Enseñanza",
                "Actividades de atención de la salud humana y de asistencia social",
                "Actividades artísticas, de entretenimiento y recreativas", "Otras actividades de servicios",
                "Actividades de los hogares como empleadores", "Actividades de organizaciones y órganos extraterritoriales",
                "No sabe / No responde"]


def test_sector_table_reads_every_section_and_adds_up():
    import importlib.util
    from pathlib import Path

    from chilelatido.ine import read_sector_table

    headers = (["Total de personas ocupadas (formales)"] + [f"{n} (formales)" for n in SECTOR_NAMES]
               + ["Total de personas ocupadas (informales)"] + [f"{n} (informales)" for n in SECTOR_NAMES])
    rows = []
    for i, (year, quarter) in enumerate([(2026, "Jul - Sep"), (2026, "Ago - Oct")]):
        formal = [100.0 + i] * 21 + ["flag"]  # synthetic; the last sector has no figure ("-" in INE's file)
        informal = [40.0 - i] * 21 + ["flag"]
        rows.append((year, quarter, [sum(formal[:21])] + formal + [sum(informal[:21])] + informal))
    data = workbook({"AS": (headers, rows)})
    frame = read_sector_table(data)
    assert frame["sector"].nunique() == 23 and frame["month"].max() == pd.Timestamp("2026-10-01")
    commerce = frame[(frame["sector"] == "commerce") & (frame["month"] == pd.Timestamp("2026-10-01"))].iloc[0]
    assert commerce["formal"] == 101.0 and commerce["informal"] == 39.0
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("pull_ine_ene", root / "scripts" / "pull_ine_ene.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.check("sectors", frame) == []
    broken = workbook({"AS": ([h for h in headers if not h.startswith("Enseñanza")],
                              [(y, q, v[:16] + v[17:]) for y, q, v in rows])})
    with pytest.raises(LayoutError):
        read_sector_table(broken)


def test_hours_columns():
    from chilelatido.ine import HOURS_COLUMNS

    headers = ["Población ocupada [2]", "Personas ocupadas que trabajaron entre 1 y 30 horas habituales",
               "Personas ocupadas que declararon horas trabajadas",
               "Promedio de horas efectivas trabajadas a la semana (incluyendo personas ocupadas ausentes) [7]",
               "Promedio de horas efectivas trabajadas a la semana (excluyendo personas ocupadas ausentes) [8]",
               "Promedio de horas habitualmente  trabajadas a la semana"]
    rows = [(2026, "Jul - Sep", [9300.0, 1500.0, 9290.0, 36.1, 39.2, 40.5]),
            (2026, "Ago - Oct", [9350.0, 1510.0, 9340.0, 36.4, 39.5, 40.6])]  # synthetic
    frame = read_moving_quarters(workbook({"AS": (headers, rows)}), HOURS_COLUMNS)
    assert list(frame.columns) == ["month", "employed", "employed_reporting_hours", "hours_effective",
                                   "hours_effective_present", "hours_usual"]
    assert frame["hours_effective"].iloc[-1] == 36.4


def test_age_table_and_age_adjusted_rates():
    from chilelatido.ine import AGE_SHEETS, age_adjusted, read_age_table

    headers = ["Población en edad de trabajar (Total)", "Fuerza de trabajo (Total)", "Población ocupada (Total)",
               "Fuera de la fuerza de trabajo (Total)", "Tasa de desocupación [1]", "Tasa de ocupación [2]",
               "Tasa de participación [3]"]
    quarters = [(2019, "Oct - Dic"), (2019, "Nov - Ene"), (2020, "Dic - Feb")]  # end in Dec 2019, Jan and Feb 2020
    sheets = {}
    for i, age in enumerate(AGE_SHEETS):
        rows = []
        for j, (year, quarter) in enumerate(quarters):
            # synthetic: the oldest group grows after 2019 and participates less; other groups stay the same
            population = 1000.0 + (400.0 if (age == "65-Más" and j == 2) else 0.0)
            force = population * (0.2 if age == "65-Más" else 0.7)
            employed = force * 0.9
            rows.append((year, quarter, [population, force, employed, population - force, 10.0, employed / population * 100,
                                         force / population * 100]))
        sheets[age] = (headers, rows)
    table = read_age_table(workbook(sheets))
    assert set(table["age"]) == set(AGE_SHEETS) and len(table) == 18 and table["month"].max() == pd.Timestamp("2020-02-01")
    rates = age_adjusted(table)
    latest = rates.iloc[-1]
    assert abs(rates["participation"].iloc[0] - rates["participation_adjusted"].iloc[0]) < 1e-9  # base year: equal
    assert latest["participation"] < latest["participation_adjusted"]  # aging pulls the actual rate down
    assert abs(latest["participation_adjusted"] - (5 * 70 + 20) / 6) < 1e-9
