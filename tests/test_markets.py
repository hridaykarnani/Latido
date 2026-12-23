"""Offline tests for the daily IPSA reader (chilelatido.markets). The payloads are synthetic, shaped like findic.cl's."""

import pandas as pd
import pytest

from chilelatido import site
from chilelatido.markets import merge_closes, parse_findic, read_closes, read_meta, write_closes


def synthetic_payload(rows, code="ipsa"):
    return {"version": "1.3.0", "autor": "findic.cl", "codigo": code, "nombre": "IPSA (synthetic)",
            "unidad_medida": "Puntos", "serie": [{"fecha": day, "valor": value} for day, value in rows]}


def test_parse_findic_sorts_the_closes_and_dates_them():
    # The API lists the newest first; a null value is skipped.
    payload = synthetic_payload([("2026-12-22", 10514.02), ("2026-12-21", 10501.12), ("2026-12-18", None),
                                 ("2026-12-17", 10639.11)])
    closes = parse_findic(payload)
    assert list(closes.index.strftime("%Y-%m-%d")) == ["2026-12-17", "2026-12-21", "2026-12-22"]
    assert closes.iloc[-1] == 10514.02 and closes.index.name == "date"
    assert parse_findic(synthetic_payload([])).empty


def test_parse_findic_refuses_other_indicators_and_broken_values():
    with pytest.raises(ValueError):
        parse_findic(synthetic_payload([("2026-12-22", 39000.0)], code="uf"))
    with pytest.raises(ValueError):
        parse_findic(synthetic_payload([("2026-12-22", 0.0)]))  # a broken value, not a level the index has had
    with pytest.raises(ValueError):
        parse_findic({"codigo": "ipsa"})


def test_merge_keeps_old_days_and_takes_new_values(tmp_path):
    old = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"]))
    new = pd.Series([3.5, 4.0], index=pd.to_datetime(["2026-12-03", "2026-12-04"]))
    merged = merge_closes(old, new)
    assert list(merged) == [1.0, 2.0, 3.5, 4.0]
    write_closes(merged, tmp_path / "ipsa_daily.csv", {"source": "findic.cl"})
    assert list(read_closes(tmp_path / "ipsa_daily.csv")) == [1.0, 2.0, 3.5, 4.0]
    assert read_meta(tmp_path / "ipsa_daily.csv") == {"source": "findic.cl"}


def test_site_uses_daily_closes_when_present(tmp_path):
    days = pd.bdate_range("2025-01-02", "2026-12-21")
    closes = pd.Series([8000 + i for i in range(len(days))], index=days, dtype=float)
    write_closes(closes, tmp_path / "data" / "licensed" / "ipsa_daily.csv", {"source": "findic.cl"})
    from datetime import datetime, timezone

    site.build(tmp_path / "data" / "series", tmp_path / "out", now=datetime(2026, 12, 22, tzinfo=timezone.utc),
               calendar_path=tmp_path / "none.csv")
    home = (tmp_path / "out" / "index.html").read_text()
    spanish = home.split('<div class="lang-version" lang="en" hidden>')[0]
    assert '<span class="tile-source">findic.cl</span>' in spanish and "21 dic" in spanish
    markets = (tmp_path / "out" / "mercados" / "index.html").read_text()
    assert "cierre diario" in markets and "no se ofrecen para descarga" in markets
    assert "datos/chart-ipsa.csv" not in markets  # licensed closes are shown, not passed on
