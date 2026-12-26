"""Offline tests for the calculators (Inflación, Calculadora). The series below are synthetic, made up for the tests.
The script (site/static/tools.js) is run with node, when node is installed, to check that it gives the same text as
the Python that writes the page's default results."""

import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series

ROOT = Path(__file__).resolve().parents[1]
TODAY = pd.Timestamp("2026-12-26")


def write_inputs(root: Path) -> None:
    old_months = pd.date_range("1970-01-01", "2009-12-01", freq="MS")
    old = pd.Series(100 * np.exp(np.linspace(-6, 0, len(old_months))), index=old_months)
    old = old / old[pd.Timestamp("2008-12-01")] * 100  # December 2008 = 100
    write_series("cpi_index_hist", old, root / "series")
    new_months = pd.date_range("2009-12-01", "2026-11-01", freq="MS")
    new = pd.Series(np.round(57.31 * np.exp(np.linspace(0, 0.69, len(new_months))), 2), index=new_months)
    write_series("cpi_index", new, root / "series")
    # INE's published changes: the same as the index's, except one 12-month change and one monthly change set apart,
    # which the calculator must use as published.
    yoy = (new / new.shift(12) - 1).dropna() * 100
    yoy[pd.Timestamp("2025-12-01")] = 9.9
    write_series("cpi_yoy", yoy.round(1), root / "series")
    full = pd.concat([old[old.index < pd.Timestamp("2009-12-01")] * new.iloc[0] / old.iloc[-1], new]).sort_index()
    mom = (full / full.shift(1) - 1).dropna() * 100
    mom[pd.Timestamp("2026-03-01")] = 7.7
    write_series("cpi_var_hist", mom.round(1), root / "series")
    days = pd.date_range("1977-08-01", "2027-01-09", freq="D")
    uf = pd.Series(np.round(389.1 * np.exp(np.linspace(0, 4.67, len(days))), 2), index=days)
    write_series("uf", uf, root / "series")
    months = pd.date_range("1990-01-01", "2027-01-01", freq="MS")
    write_series("utm", pd.Series(np.round(np.linspace(5000, 73239, len(months))), index=months), root / "series")


def converter(tmp_path):
    from chilelatido.site.tools import converter_data

    write_inputs(tmp_path)
    return converter_data(Data(tmp_path / "series", today=TODAY.date()))


def test_the_cpi_is_spliced_in_december_2009_and_starts_in_october_1975(tmp_path):
    from chilelatido.site.tools import cpi_index

    write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    cpi = cpi_index(d)
    old, new = d("cpi_index_hist"), d("cpi_index")
    assert cpi.index[0] == pd.Timestamp("1975-10-01") and cpi.index[-1] == pd.Timestamp("2026-11-01")
    assert cpi[pd.Timestamp("2009-12-01")] == new[pd.Timestamp("2009-12-01")]
    # Before the splice the old index keeps its own monthly changes.
    ratio = cpi[pd.Timestamp("1990-06-01")] / cpi[pd.Timestamp("1989-06-01")]
    assert ratio == pytest.approx(old[pd.Timestamp("1990-06-01")] / old[pd.Timestamp("1989-06-01")], rel=1e-12)


def test_the_uf_is_stored_as_cents_and_read_back_exactly(tmp_path):
    from chilelatido.site.tools import uf_on

    data = converter(tmp_path)
    uf = Data(tmp_path / "series")("uf")
    for day in ("1977-08-01", "1999-03-15", "2026-12-26", "2027-01-09"):
        assert uf_on(data, day) == pytest.approx(float(uf[pd.Timestamp(day)]), abs=1e-9)
    assert uf_on(data, "1977-07-31") is None and uf_on(data, "2027-01-10") is None and uf_on(data, "2026-02-30") is None


@pytest.mark.parametrize("text,lang,value", [
    ("100.000", "es", 100000), ("100.000,50", "es", 100000.5), ("$ 1.000.000", "es", 1e6), ("10,5", "es", 10.5),
    ("1.5", "es", 1.5), ("41630.28", "es", 41630.28), ("10 UF", "es", 10), ("1,500.50", "en", 1500.5),
    ("100,000", "en", 100000), ("10.5", "en", 10.5), ("10,5", "en", 10.5)])
def test_amounts_read_as_people_type_them(text, lang, value):
    from chilelatido.site.tools import parse_amount

    assert parse_amount(text, lang) == pytest.approx(value)


@pytest.mark.parametrize("text", ["", "abc", "1.2.3,4,5", "1,2,3", "-5", "1e5"])
def test_amounts_that_are_not_numbers(text):
    from chilelatido.site.tools import parse_amount

    assert math.isnan(parse_amount(text, "es")) or parse_amount(text, "es") <= 0


def tools_for(tmp_path, lang):
    from chilelatido.site.tools import calculator_section

    write_inputs(tmp_path)
    f = F(lang, today=TODAY.date())
    section = calculator_section(Data(tmp_path / "series", today=TODAY.date()), f)
    return {tool.kind: tool for panel in section.panels for tool in panel.charts}


def plain(parts) -> str:
    return "".join(text for text, _ in parts)


CASES = [
    ("cpi", {"amount": "100.000", "fromYear": 2025, "fromMonth": 11, "toYear": 2026, "toMonth": 11}),
    ("cpi", {"amount": "100.000", "fromYear": 2025, "fromMonth": 12, "toYear": 2024, "toMonth": 12}),
    ("cpi", {"amount": "250.000", "fromYear": 2026, "fromMonth": 2, "toYear": 2026, "toMonth": 3}),
    ("cpi", {"amount": "1.500,75", "fromYear": 1990, "fromMonth": 1, "toYear": 2026, "toMonth": 11}),
    ("cpi", {"amount": "1.000.000", "fromYear": 2026, "fromMonth": 11, "toYear": 1976, "toMonth": 3}),
    ("cpi", {"amount": "100", "fromYear": 2026, "fromMonth": 11, "toYear": 2026, "toMonth": 11}),
    ("cpi", {"amount": "100", "fromYear": 2026, "fromMonth": 12, "toYear": 2026, "toMonth": 11}),
    ("cpi", {"amount": "0", "fromYear": 2025, "fromMonth": 11, "toYear": 2026, "toMonth": 11}),
    ("uf", {"amount": "10", "direction": "pesos", "day": "2026-12-26"}),
    ("uf", {"amount": "1", "direction": "pesos", "day": "1990-01-31"}),
    ("uf", {"amount": "2,5", "direction": "pesos", "day": "2027-01-09"}),
    ("uf", {"amount": "1.000.000", "direction": "unit", "day": "2020-01-01"}),
    ("uf", {"amount": "10", "direction": "pesos", "day": "1970-01-01"}),
    ("uf", {"amount": "10", "direction": "pesos", "day": ""}),
    ("utm", {"amount": "1", "direction": "pesos", "whenYear": 2026, "whenMonth": 12}),
    ("utm", {"amount": "2,25", "direction": "pesos", "whenYear": 2000, "whenMonth": 6}),
    ("utm", {"amount": "500.000", "direction": "unit", "whenYear": 2027, "whenMonth": 1}),
    ("utm", {"amount": "1", "direction": "pesos", "whenYear": 2027, "whenMonth": 2}),
]


def english(inputs: dict) -> dict:
    """The same inputs typed the English way."""
    amount = inputs["amount"].replace(".", "#").replace(",", ".").replace("#", ",")
    return inputs | {"amount": amount}


def test_python_results(tmp_path):
    from chilelatido.site.tools import compute

    es = tools_for(tmp_path, ES)
    data = es["cpi"].data
    out = {i: plain(compute(kind, data, es[kind].text, inputs)["result"]) for i, (kind, inputs) in enumerate(CASES)}
    assert out[5] == "Elija dos meses distintos."
    assert out[6].startswith("El IPC está disponible de octubre de 1975 a noviembre de 2026")
    assert out[7] == "Escriba un monto mayor que cero."
    assert out[9].startswith("1 UF equivale a $")
    assert out[10].startswith("2,5 UF equivalen a $") and "9 de enero de 2027" in out[10]
    assert out[12].startswith("La UF está disponible del 1 de agosto de 1977 al 9 de enero de 2027")
    assert out[13] == "Escriba una fecha válida."
    assert out[15].startswith("2,25 UTM equivalen a $")
    assert out[17].startswith("La UTM está disponible de enero de 1990 a enero de 2027")
    # Over 12 months and over one month the published change is used, not the ratio of the indices.
    year = compute("cpi", data, es["cpi"].text, {"amount": "100", "fromYear": 2024, "fromMonth": 12, "toYear": 2025,
                                                "toMonth": 12})
    assert plain(year["detail"]).endswith("el IPC subió 9,9%.") and "$109,9" not in plain(year["result"])
    assert "$110" in plain(year["result"])
    month = compute("cpi", data, es["cpi"].text, {"amount": "100", "fromYear": 2026, "fromMonth": 2, "toYear": 2026,
                                                 "toMonth": 3})
    assert plain(month["detail"]).endswith("el IPC subió 7,7%.")
    two = compute("cpi", data, es["cpi"].text, {"amount": "100", "fromYear": 2023, "fromMonth": 12, "toYear": 2025,
                                               "toMonth": 12})
    assert "9,9" not in plain(two["detail"])
    # Going back divides by the same published change that going forward multiplies by.
    forward = compute("cpi", data, es["cpi"].text, {"amount": "100", "fromYear": 2000, "fromMonth": 1, "toYear": 2010,
                                                   "toMonth": 1})
    back = compute("cpi", data, es["cpi"].text, {"amount": "100", "fromYear": 2010, "fromMonth": 1, "toYear": 2000,
                                                "toMonth": 1})
    assert plain(forward["detail"]) == plain(back["detail"])


def test_the_page_shows_the_default_results(tmp_path):
    es, en = tools_for(tmp_path, ES), tools_for(tmp_path / "en", EN)
    assert str(es["cpi"].result).startswith("$100.000 de noviembre de 2025 equivalen a <strong>$")
    assert str(en["cpi"].result).startswith("$100,000 in November 2025 is worth <strong>$")
    assert "26 de diciembre de 2026" in str(es["uf"].result) and "December 2026" in str(en["utm"].result)
    assert ";" not in json.dumps([t.text for t in es.values()] + [t.text for t in en.values()], ensure_ascii=False)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_script_gives_the_same_text(tmp_path):
    from chilelatido.site.tools import compute

    es, en = tools_for(tmp_path, ES), tools_for(tmp_path / "en", EN)
    data = es["cpi"].data
    cases = []
    for kind, inputs in CASES:
        cases.append({"kind": kind, "text": es[kind].text, "inputs": inputs})
        cases.append({"kind": kind, "text": en[kind].text, "inputs": english(inputs)})
    payload = tmp_path / "cases.json"
    payload.write_text(json.dumps({"data": data, "cases": cases}, ensure_ascii=False), encoding="utf-8")
    script = (
        "const t = require(process.argv[1]); const fs = require('fs');"
        "const p = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));"
        "const out = p.cases.map(c => { const r = t.compute(c.kind, p.data, c.text, c.inputs);"
        "  return {result: r.result.map(x => [x.text, !!x.strong]), detail: r.detail.map(x => [x.text, !!x.strong])}; });"
        "process.stdout.write(JSON.stringify(out));")
    run = subprocess.run(["node", "-e", script, str(ROOT / "site" / "static" / "tools.js"), str(payload)],
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    got = json.loads(run.stdout)
    for case, js in zip(cases, got):
        py = compute(case["kind"], data, case["text"], case["inputs"])
        assert [list(p) for p in py["result"]] == js["result"], (case, js)
        assert [list(p) for p in py["detail"]] == js["detail"], (case, js)


def test_the_real_index_gives_ines_published_changes():
    """On the committed data: the spliced index reproduces INE's published monthly changes from 1976 to 2009, where the
    calculator uses ratios, and the calculator gives the published figures over one month and 12 months."""
    from chilelatido.site.tools import converter_data, cpi_change

    d = Data(ROOT / "data" / "series")
    if d("cpi_index_hist") is None or d("cpi_yoy") is None:
        pytest.skip("no committed CPI data")
    data = converter_data(d)["cpi"]
    monthly = d("cpi_var_hist")
    for when in pd.date_range("1976-01-01", "2009-12-01", freq="MS"):
        before = when - pd.DateOffset(months=1)
        ratio = data["v"][(when.year - 1975) * 12 + when.month - 10] / data["v"][(before.year - 1975) * 12 + before.month - 10]
        assert round((ratio - 1) * 100, 1) == pytest.approx(round(float(monthly[when]), 1), abs=1e-9), when
    for when, value in d("cpi_yoy").dropna().items():
        assert cpi_change(data, (when.year - 1, when.month), (when.year, when.month)) == round(float(value), 1)
