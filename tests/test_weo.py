"""Offline tests for Internacional's country comparison from the IMF's World Economic Outlook. Every number below is
synthetic, made up for the tests."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd

from chilelatido import site
from chilelatido.imf import COUNTRIES, DEFAULT, INDICATORS
from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
CODES = [code for code, *_ in COUNTRIES]
YEARS = list(range(1990, 2032))


def write_weo(root, first=2026, overrides=None):
    """Synthetic WEO files: every economy at 2.0 in every year and indicator, then ``overrides``
    {(indicator, code): {year: value or None}}."""
    folder = root / "imf"
    folder.mkdir(parents=True, exist_ok=True)
    for indicator, *_ in INDICATORS:
        frame = pd.DataFrame({"year": YEARS} | {code: [2.0] * len(YEARS) for code in CODES})
        for (ind, code), values in (overrides or {}).items():
            if ind == indicator:
                for year, v in values.items():
                    frame.loc[frame["year"] == year, code] = v
        frame.to_csv(folder / f"{indicator}.csv", index=False)
    (folder / "source.json").write_text(json.dumps({"edition": "October 2026", "first_projection": first}))
    return root / "series"


def growth(root):
    return write_weo(root, overrides={
        ("NGDP_RPCH", "CHL"): {2026: 0.6, 2027: 2.6},
        ("NGDP_RPCH", "LAC"): {2027: 2.5},
        ("NGDP_RPCH", "WLD"): {2027: 3.4},
        ("NGDP_RPCH", "ARG"): {y: None for y in range(2016, 2032)},  # a series that stopped long ago
    })


def test_one_chart_per_indicator_with_every_economy_in_the_pool(tmp_path):
    from chilelatido.site.weo import compare_section

    section = compare_section(Data(growth(tmp_path)), F(ES))
    picker, switch = section.panels[0].charts
    assert picker.is_picker and not picker.is_switch and picker.target == switch.key
    assert [v.id for v in switch.views] == [f"es-chart-weo-{i.lower()}" for i, *_ in INDICATORS]
    view = switch.views[0]
    pool = {p["code"] for p in view.spec["pool"]}
    assert "ARG" not in pool and "CHL" in pool and len(pool) == len(CODES) - 1  # Argentina's growth stopped in 2015
    assert "ARG" in {p["code"] for p in switch.views[1].spec["pool"]}  # its inflation did not
    # The default economies, in order and with their colors, drawn by the server.
    assert [(s["name"], s["slot"]) for s in view.spec["series"]] == [
        ("Chile", 1), ("América Latina y el Caribe", 2), ("Estados Unidos", 3), ("China", 4)]
    assert [code for code, _, _ in picker.chosen] == DEFAULT and picker.default == "CHL,LAC,USA,CHN"
    assert view.spec["picker"] == "weo" and view.spec["dashFrom"] == "2026-01-01" and view.spec["projected"] == "proy."
    # Years from the first projection on are marked in the data table, the ones before are not.
    labels = [row[0] for row in view.table_rows]
    assert labels[0] == "2031 (proy.)" and "2026 (proy.)" in labels and "2025" in labels


def test_reading_names_both_years_and_the_edition(tmp_path):
    from chilelatido.site.weo import compare_section

    root = growth(tmp_path)
    es = compare_section(Data(root), F(ES)).panels[0].reading
    en = compare_section(Data(root), F(EN)).panels[0].reading
    assert es == ("En el informe Perspectivas de la economía mundial de octubre de 2026, el FMI proyecta que el PIB de "
                  "Chile crecerá 0,6% en 2026 y 2,6% en 2027. Para 2027 proyecta 2,5% en América Latina y el Caribe y "
                  "3,4% en el mundo.")
    assert en == ("In the October 2026 World Economic Outlook, the IMF projects Chile's GDP to grow 0.6% in 2026 and "
                  "2.6% in 2027. For 2027 it projects 2.5% for Latin America and the Caribbean and 3.4% for the world.")
    assert ";" not in es + en


def test_no_files_no_section(tmp_path):
    from chilelatido.site.weo import compare_section

    assert compare_section(Data(tmp_path / "series"), F(ES)) is None


def test_pool_data_are_stored_once_and_pickers_are_not_charts(tmp_path):
    from chilelatido.site.pages import page_charts, share_chart_data
    from chilelatido.site.search import _chart_entries
    from chilelatido.site.weo import compare_section

    root = growth(tmp_path)
    es, en = compare_section(Data(root), F(ES)), compare_section(Data(root), F(EN))
    versions = [SimpleNamespace(page=SimpleNamespace(sections=[s])) for s in (es, en)]
    charts = list(page_charts(versions))
    assert len(charts) == 2 * len(INDICATORS) and all(not getattr(c, "is_picker", False) for c in charts)
    store = share_chart_data(charts)
    for chart in charts:
        assert all("d" in p and "t" not in p and "v" in store[p["d"]] for p in chart.page_spec["pool"])
        assert chart.spec["pool"][0]["t"]  # the chart itself keeps its data for the table and CSV
    # The same numbers in both languages and across economies take one entry each.
    assert len(store) < sum(len(c.spec["pool"]) for c in charts) / 2
    entries = _chart_entries("internacional", es.panels[0].charts, en.panels[0].charts, ("Internacional", "International"))
    assert len(entries) == len(INDICATORS) and {e[2] for e in entries} == {f"chart-weo-{i.lower()}" for i, *_ in INDICATORS}


def test_the_page_carries_the_picker_in_both_languages(tmp_path):
    root = growth(tmp_path)
    site.build(root, tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    page = (tmp_path / "out" / "internacional" / "index.html").read_text()
    spanish, english = page.split('<div class="lang-version" lang="en" hidden>')
    assert spanish.count('<div class="picker" data-key="weo"') == 1 and english.count('<div class="picker" data-key="weo"') == 1
    assert 'data-default="CHL,LAC,USA,CHN"' in spanish and 'data-max="4"' in spanish
    # Shown by the script, which also does the adding and removing: without it the legends name the economies.
    assert 'data-add="Agregar una economía" data-full="Quite una para agregar otra" data-remove="Quitar" hidden>' in spanish
    assert '<li class="pick" data-code="CHL" data-slot="1">' in spanish and 'aria-label="Remove Chile"' in english
    assert '<option value="ARG">Argentina</option>' in spanish and '<option value="CHL" disabled>Chile</option>' in spanish
    assert '<optgroup label="Country groups">' in english
    # Internacional opens with world markets when there are any, then the comparison.
    assert spanish.index('id="comparar"') < spanish.index('id="crecimiento"')
