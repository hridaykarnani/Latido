"""Offline tests for the unemployment-insurance claims (chilelatido.sp.read_claims and the Empleo panel). The
spreadsheet here is synthetic, laid out like the Superintendencia de Pensiones' solicitudes1.xlsx."""

import io
from datetime import datetime

import pandas as pd
import pytest

from chilelatido.sp import read_claims


def workbook(rows, title="Número de solicitudes de pago de una prestación por cesantía aceptado en el mes", total="Total"):
    head = [[title] + [None] * 4, [None] * 5, ["Mes", "C. Indefinido", None, "Trabajadores de Casa Particular", total],
            [None, "Masculino", None, "Masculino", None]]
    body = [[datetime(y, m, 1), 1, 2, "-", v] for (y, m), v in rows]
    notes = [["Notas:", None, None, None, None], ["(7) La columna 'Total' incluye ...", None, None, None, None]]
    buffer = io.BytesIO()
    pd.DataFrame(head + body + notes).to_excel(buffer, header=False, index=False)
    return buffer.getvalue()


def test_read_claims_takes_the_total_column():
    data = workbook([((2025, 10), 108730), ((2025, 11), 95000), ((2026, 10), 120000)])
    claims = read_claims(data)
    assert claims.index.strftime("%Y-%m").tolist() == ["2025-10", "2025-11", "2026-10"]
    assert claims.tolist() == [108730, 95000, 120000]


def test_read_claims_checks_the_layout():
    with pytest.raises(ValueError):
        read_claims(workbook([((2025, 10), 1)], title="Cotizantes"))
    with pytest.raises(ValueError):
        read_claims(workbook([((2025, 10), 1)], total="Suma"))


def test_claims_panel(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.labor_panels import claims_panel

    months = pd.date_range("2023-01-01", "2026-10-01", freq="MS")
    values = [100000.0] * (len(months) - 12) + [110000.0] * 12  # synthetic: 10% more in the last year
    (tmp_path / "sp").mkdir()
    pd.DataFrame({"month": months.strftime("%Y-%m-%d"), "claims": values}).to_csv(tmp_path / "sp" / "claims.csv", index=False)
    (tmp_path / "series").mkdir()
    panel = claims_panel(Data(tmp_path / "series"), F(ES))
    assert panel.reading == ("En oct 2026 se aceptaron 110.000 solicitudes de pago del seguro de cesantía, +10,0% respecto "
                             "del mismo mes de un año antes. En los últimos tres meses, la variación fue +10,0% frente a "
                             "los mismos meses del año anterior.")


def trigger_workbook(rows):
    head = [["Cálculo de tasa de desempleo promedio de los últimos 4 años para activar los giros adicionales", None, None,
             None, None, None],
            ["(art. 25 Ley 19.728)", None, None, None, None, None], [None] * 6,
            ["Mes de Reporte INE", "Trimestre", "Tasa de Desempleo (Nueva Encuesta de Empleo- Serie Empalmada) 1",
             "Tasa desempleo promedio últimos 4 años 2", "Tasa desempleo de activación", "Observación"]]
    body = [[datetime(y, m, 1), label, rate, avg, None if avg is None else avg + 1, note]
            for (y, m), label, rate, avg, note in rows]
    buffer = io.BytesIO()
    pd.DataFrame(head + body + [["Notas:", None, None, None, None, None]]).to_excel(buffer, header=False, index=False)
    return buffer.getvalue()


def test_read_trigger_dates_quarters_by_their_last_month(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.labor_panels import extra_payments_panel
    from chilelatido.sp import read_trigger

    data = trigger_workbook([  # synthetic
        ((2020, 1), "Oct-Dic 19", 7.0, None, None),
        ((2026, 9), "Jun-Ago 26", 9.0, 8.5, "No se activan giros adicionales"),
        ((2026, 10), "Jul-Sept 26", 9.8, 8.6, "Se activan dos giros adicionales"),
        ((2026, 11), "Ago-Oct 26", 10.0, 8.6, "Se activan dos giros adicionales"),
    ])
    table = read_trigger(data)
    assert table.index.strftime("%Y-%m").tolist() == ["2026-08", "2026-09", "2026-10"]
    assert table["activated"].tolist() == [False, True, True] and table["threshold"].iloc[-1] == 9.6
    (tmp_path / "sp").mkdir()
    table.reset_index().assign(month=lambda t: t["month"].dt.strftime("%Y-%m-%d")).to_csv(
        tmp_path / "sp" / "extra_payments_trigger.csv", index=False)
    (tmp_path / "series").mkdir()
    reading = extra_payments_panel(Data(tmp_path / "series"), F(ES)).reading
    assert reading.startswith("En ago–oct 2026, la tasa de desocupación (10,00%) superó en 0,40 puntos")
    assert reading.endswith("Están activados desde el trimestre jul–sept 2026.")
