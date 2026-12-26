"""Offline tests for the region picker (Empleo and Actividad, Regiones). Every series here is synthetic, made up for
the tests."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from chilelatido import site
from chilelatido.ine import ENE_REGION_SHEETS
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.regions import (
    FALLBACK,
    KEY,
    REGIONS,
    default_regions,
    region_chart,
)
from chilelatido.tidy import write_series

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
CODES = [code for code, _ in REGIONS]


def monthly(values, start="2024-08-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def quarterly(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="QS"), dtype=float)


def write_shares(root, sizes):
    """Synthetic regional GDP at current prices for 2025: ``sizes`` {code: value}, 10 for the rest."""
    for code in CODES:
        write_series(f"gdp_nom_r{code}", pd.Series([sizes.get(code, 10.0)], index=pd.DatetimeIndex(["2025-01-01"])), root)


def write_labor(root):
    """Synthetic ENE by region, 15 moving quarters to October 2025: every region employs 100 thousand (the Metropolitan
    Region 1,000) with no change in a year, except Maule (−3%), Tarapacá (+4%) and the Metropolitan Region (−1%);
    unemployment 8% everywhere and 10% in the Metropolitan Region in the last quarter."""
    total = pd.Series(0.0, index=monthly([0.0] * 15).index)
    for code in CODES:
        level = 1000.0 if code == "13" else 100.0
        change = {"07": -0.03, "01": 0.04, "13": -0.01}.get(code, 0.0)
        employed = monthly([level] * 14 + [level * (1 + change)])
        write_series(f"employed_r{code}", employed, root)
        total += employed
        write_series(f"unemp_r{code}", monthly([8.0] * 14 + [10.0 if code == "13" else 8.0]), root)
    write_series("employed_nsa", total, root)
    write_series("unemployment_nsa", monthly([8.0] * 14 + [8.7]), root)
    ine = root.parent / "ine"
    ine.mkdir(parents=True, exist_ok=True)
    months = monthly([0.0] * 15).index
    rows = [{"month": m.strftime("%Y-%m-%d"), "region": sheet, "formal": 70.0, "informal": 30.0,
             "informality_rate": 35.0 if sheet == "AR" else 30.0} for m in months for sheet in ENE_REGION_SHEETS]
    pd.DataFrame(rows).to_csv(ine / "ene_informality_regions.csv", index=False)
    national = {"formal": 1750.0, "informal": 715.0, "formal_men": 1000.0, "informal_men": 400.0, "formal_women": 750.0,
                "informal_women": 315.0, "informality_rate": 29.0, "informality_rate_men": 28.6, "informality_rate_women": 29.6}
    pd.DataFrame({"month": [m.strftime("%Y-%m-%d") for m in months]} | {k: [v] * 15 for k, v in national.items()}).to_csv(
        ine / "ene_informality.csv", index=False)


def test_the_default_regions_are_the_four_largest_economies(tmp_path):
    root = tmp_path / "series"
    write_shares(root, {"13": 400.0, "02": 120.0, "05": 80.0, "08": 70.0, "06": 60.0})
    assert default_regions(Data(root)) == ["13", "02", "05", "08"]
    write_shares(root, {"13": 400.0, "02": 120.0, "07": 90.0, "05": 80.0, "08": 70.0})
    assert default_regions(Data(root)) == ["13", "02", "07", "05"]
    # A region without the latest year: the four largest regional economies of every year since 2013.
    (root / "gdp_nom_r11.csv").unlink()
    assert default_regions(Data(root)) == list(FALLBACK) == ["13", "02", "05", "08"]


def test_a_region_chart_carries_every_region_and_keeps_its_gray_reference(tmp_path):
    root = tmp_path / "series"
    write_shares(root, {"13": 400.0, "02": 120.0, "05": 80.0, "08": 70.0})
    pool = {code: monthly([float(i)] * 13) for i, code in enumerate(CODES)}
    pool["11"] = None  # a region without data is left out of the pool
    c = region_chart(F(ES), Data(root), "chart-test", "Prueba", ("Nacional", monthly([5.0] * 13)), pool, since="2024-01-01")
    reference, *chosen = c.spec["series"]
    assert reference["name"] == "Nacional" and reference["slot"] == 0 and reference["ref"] and reference["kind"] == "line"
    assert [(s["name"], s["slot"]) for s in chosen] == [("Metropolitana", 1), ("Antofagasta", 2), ("Valparaíso", 3),
                                                        ("Biobío", 4)]
    assert c.spec["picker"] == KEY and [s["name"] for s in c.spec["fixed"]] == ["Nacional"]
    assert len(c.spec["pool"]) == 15 and "11" not in {p["code"] for p in c.spec["pool"]}
    assert c.table_head == ["Período", "Nacional", "Metropolitana", "Antofagasta", "Valparaíso", "Biobío"]


def test_a_reference_line_must_be_gray():
    from chilelatido.site.charts import chart

    with pytest.raises(ValueError, match="slot 0"):
        chart(F(ES), "chart-x", "x", [("Nacional", monthly([1.0, 2.0]), 1, "reference")], since="2024-01-01")


def test_empleo_regions_compare_picked_regions_with_the_country(tmp_path):
    from chilelatido.site.tracker_panels import regions_section

    root = tmp_path / "series"
    write_shares(root, {"13": 400.0, "02": 120.0, "05": 80.0, "08": 70.0})
    write_labor(root)
    for lang in (ES, EN):
        section = regions_section(Data(root), F(lang))
        picker, switch = section.panels[0].charts
        assert picker.is_picker and picker.key == KEY and picker.target == switch.key == "chart-unemployment-regions"
        assert picker.default == "13,02,05,08" and len(picker.groups[0][1]) == 16
        assert switch.labels == (["Desocupación", "Empleo", "Informalidad"] if lang == ES
                                 else ["Unemployment", "Employment", "Informality"])
        for view in switch.views:
            assert view.spec["series"][0]["ref"] and view.spec["fixed"][0]["slot"] == 0 and len(view.spec["pool"]) == 16
        reading = section.panels[0].reading
        titles = [b.title for b in section.bars]
        if lang == ES:
            assert ("Frente a un año antes, el número de ocupados creció en 1 de las 16 regiones: las mayores caídas fueron "
                    "las de Maule (−3,0%) y la Región Metropolitana (−1,0%), y el mayor crecimiento, el de Tarapacá "
                    "(+4,0%).") in reading
            # 990 of 2,490 thousand employed, 10 thousand fewer than a year earlier
            assert "En la Región Metropolitana, con 40% de los ocupados del país, el empleo cayó 1,0% (10 mil personas menos)." in reading
            assert "La informalidad fue más alta en La Araucanía (35,0%)" in reading
            assert titles[1] == "Ocupados por región, ago–oct 2025, variación en 12 meses, %"
            rows = {r.label: r for r in section.bars[1].rows}
            assert rows["Maule"].value == "−3,0%" and rows["Metropolitana"].highlight
            assert rows["Metropolitana"].period == "990 mil ocupados"
            employment = switch.views[1]
            assert employment.spec["series"][0]["name"] == "Nacional" and employment.table_rows[0][2] == "−1,0%"
        else:
            assert "In the Metropolitan Region, with 40% of the country's employed, employment fell 1.0% (10 thousand fewer people)." in reading
            assert titles[1] == "Employed persons by region, Aug–Oct 2025, 12-month change, %"
        assert len(section.bars) == 3


def test_actividad_regions_add_goods_exports(tmp_path):
    from chilelatido.site.tracker_panels import regional_gdp_section

    root = tmp_path / "series"
    write_shares(root, {"13": 400.0, "02": 120.0, "05": 80.0, "08": 70.0})
    base = [100.0, 110.0, 105.0, 120.0]
    for code in CODES:
        write_series(f"gdp_r{code}", quarterly(base + [v * 1.02 for v in base] + [base[0] * 1.02 * 1.02]), root)
        size = 10.0 if code == "02" else 1.0  # Antofagasta exports the most
        change = {"02": 0.93, "09": 0.83, "12": 1.42}.get(code, 1.01)
        write_series(f"exports_r{code}", quarterly([size * v for v in base + base] + [size * base[0] * change]), root)
    write_series("gdp_regionalized", quarterly([100.0, 110.0, 105.0, 120.0, 102.0, 112.2, 107.1, 122.4, 104.04]), root)
    write_series("exports_regionalized", quarterly(base + base + [base[0] * 0.99]), root)
    for lang in (ES, EN):
        section = regional_gdp_section(Data(root), F(lang))
        picker, switch = section.panels[0].charts
        assert picker.key == KEY and picker.target == switch.key == "chart-gdp-regions"
        assert [v.id.split("-", 1)[1] for v in switch.views] == ["chart-gdp-regions", "chart-gdp-regions-4q",
                                                                 "chart-exports-regions"]  # no consumption series
        reading = section.panels[0].reading
        if lang == ES:
            assert reading.endswith("Las exportaciones de bienes cayeron en 2 de las 16 regiones. En Antofagasta, la región "
                                    "que más exporta, cayeron 7,0%.")
            exports = section.bars[1]
            assert exports.title == "Exportaciones de bienes por región, 1er trim. 2026 frente al mismo trimestre de un año antes, %"
            rows = {r.label: r for r in exports.rows}
            assert rows["Magallanes"].value == "+42,0%" and rows["La Araucanía"].value == "−17,0%"
            assert switch.views[0].spec["series"][0]["name"] == "Suma de las regiones"
        else:
            assert reading.endswith("Goods exports fell in 2 of the 16 regions. In Antofagasta, the region that exports the "
                                    "most, they fell 7.0%.")


def test_pickers_with_one_key_share_the_choice_and_store_the_reference_once(tmp_path):
    from chilelatido.site.pages import page_charts, share_chart_data
    from chilelatido.site.tracker_panels import regions_section

    root = tmp_path / "series"
    write_shares(root, {"13": 400.0, "02": 120.0, "05": 80.0, "08": 70.0})
    write_labor(root)
    es, en = regions_section(Data(root), F(ES)), regions_section(Data(root), F(EN))
    charts = list(page_charts([SimpleNamespace(page=SimpleNamespace(sections=[s])) for s in (es, en)]))
    assert len(charts) == 6 and all(not getattr(c, "is_picker", False) for c in charts)
    share_chart_data(charts)
    for c in charts:
        assert all("d" in p and "t" not in p for p in c.page_spec["pool"] + c.page_spec["fixed"])
        assert c.page_spec["fixed"][0]["d"] == c.page_spec["series"][0]["d"]  # the same numbers, one entry
    site.build(root, tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    page = (tmp_path / "out" / "empleo" / "index.html").read_text()
    spanish, english = page.split('<div class="lang-version" lang="en" hidden>')
    assert spanish.count('<div class="picker" data-key="regiones"') == 1 and english.count('<div class="picker" data-key="regiones"') == 1
    assert 'data-target="chart-unemployment-regions"' in spanish and 'data-default="13,02,05,08"' in spanish
    assert '<option value="16">Ñuble</option>' in spanish and '<optgroup label="North to south">' in english


def test_the_committed_regional_employment_adds_up_to_the_country():
    """On the committed data (not synthetic): the sixteen regions' employed add up to INE's national figure each month."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "data" / "series"
    if not (root / "employed_r13.csv").exists():
        pytest.skip("no committed regional employment")
    d = Data(root)
    total = sum(d(f"employed_r{code}") for code in CODES).dropna()
    national = d("employed_nsa").reindex(total.index)
    assert len(total) > 150 and ((total / national - 1).abs() < 0.0005).all()
