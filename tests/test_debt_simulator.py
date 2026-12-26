"""Offline tests for the debt simulator (Fiscal, Simulador de deuda). Every series, report and target below is
synthetic, made up for the tests. The script (site/static/tools.js) is run with node, when node is installed, to check
that it gives the same text and path as the Python that writes the page's default result."""

import json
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


def write_inputs(root: Path) -> None:
    quarters = pd.date_range("2006-01-01", "2026-07-01", freq="QS")
    debt = pd.Series(np.linspace(5, 44, len(quarters)), index=quarters)
    debt[debt.index.month == 10] -= 1.0  # the fourth quarter dips, as Chile's does
    write_series("fiscal_debt_gdp", debt, root / "series")
    write_series("gdp_nominal_q", pd.Series(100 * 1.015 ** np.arange(len(quarters)), index=quarters), root / "series")
    months = pd.date_range("2020-01-01", "2026-11-01", freq="MS")
    write_series("eee_gdp_lr", pd.Series(2.5, index=months), root / "series")
    (root / "dipres").mkdir(parents=True, exist_ok=True)
    rows = [("IFP 2T26", 2026, "gross_debt", 43.0), ("IFP 3T26", 2026, "gross_debt", 42.7),
            ("IFP 3T26", 2027, "gross_debt", 42.5), ("IFP 3T26", 2028, "gross_debt", 43.5),
            ("IFP 3T26", 2029, "gross_debt", 44.0), ("IFP 3T26", 2030, "gross_debt", 44.0),
            ("IFP 3T26", 2026, "actual", -1.8), ("IFP 3T26", 2027, "actual", -1.75)]
    pd.DataFrame([{"report": r, "year": y, "measure": m, "value": v, "kind": "projection", "url": ""}
                  for r, y, m, v in rows]).to_csv(root / "dipres" / "projections.csv", index=False)
    years = list(range(2006, 2026))
    pd.DataFrame({"year": years, "structural": -1.0, "actual": -1.5, "revenue": 21.0, "structural_revenue": 21.0,
                  "spending": 22.5}).to_csv(root / "dipres" / "structural.csv", index=False)


def test_the_balance_path_and_the_defaults(tmp_path):
    from chilelatido.site.debt_simulator import debt_data, simulate

    write_inputs(tmp_path)
    data = debt_data(Data(tmp_path / "series"))
    assert data["report"] == "IFP 3T26" and data["start_year"] == 2026 and data["start"] == 42.7
    # The report's actual balance for 2027, then the decree's targets (registry/fiscal_targets.csv), the last held.
    targets = pd.read_csv(ROOT / "registry" / "fiscal_targets.csv").set_index("year")["target"]
    assert data["balance"][0] == -1.75
    assert data["balance"][1:4] == [float(targets[y]) for y in (2028, 2029, 2030)]
    assert data["balance"][4:] == [float(targets[2030])] * 6
    assert data["defaults"]["growth"] == 2.5 and data["defaults"]["inflation"] == 3.0
    # The default flows are the average the report's path implies with the default growth and inflation.
    gamma = 1.025 * 1.03
    path = dict(data["dipres"])
    implied = [path[y] - path[y - 1] / gamma + data["balance"][y - 2027] for y in (2027, 2028, 2029, 2030)]
    assert data["defaults"]["flows"] == pytest.approx(round(sum(implied) / 4, 1))
    # The identity, year by year.
    out = simulate(data, 2.5, 3.0, 0.0, 1.0)
    assert out[0] == pytest.approx(42.7 / gamma - data["balance"][0] + 1.0)
    assert out[1] == pytest.approx(out[0] / gamma - data["balance"][1] + 1.0)


def test_past_flows_follow_the_identity(tmp_path):
    from chilelatido.site.debt_simulator import history, past_flows

    write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    first, last, mean = past_flows(d)
    assert (first, last) == (2010, 2025)
    end = history(d)
    growth = 1.015 ** 4 - 1
    expected = np.mean([end[y] - end[y - 1] / (1 + growth) - 1.5 for y in range(2010, 2026)])
    assert mean == pytest.approx(expected, rel=1e-9)


def words(tmp_path, lang):
    from chilelatido.site.debt_simulator import debt_data, debt_text

    write_inputs(tmp_path)
    data = debt_data(Data(tmp_path / "series"))
    return data, debt_text(F(lang), data)


def plain(parts):
    return "".join(text for text, _ in parts)


CASES = [
    {"growth": "2,5", "inflation": "3,0", "extra": "0,0", "flows": "1,0"},
    {"growth": "1,5", "inflation": "3", "extra": "1", "flows": "1"},
    {"growth": "3,5", "inflation": "3", "extra": "-0,5", "flows": "0,5"},
    {"growth": "2", "inflation": "3", "extra": "0", "flows": "0"},
    {"growth": "\u22121,0", "inflation": "4,5", "extra": "2", "flows": "1,5"},
    {"growth": "x", "inflation": "3", "extra": "0", "flows": "0"},
    {"growth": "20", "inflation": "3", "extra": "0", "flows": "0"},
]


def test_wording(tmp_path):
    from chilelatido.site.debt_simulator import compute_debt

    data, text = words(tmp_path, ES)
    out = [compute_debt(data, text, c) for c in CASES]
    assert plain(out[1]["result"]).startswith("Con estos supuestos, la deuda bruta alcanza el ancla de 45% del PIB en ")
    assert plain(out[2]["result"]).startswith("Con estos supuestos, la deuda bruta baja de 42,7% del PIB a fines de 2026")
    assert plain(out[5]["result"]).startswith("Revise los supuestos") and out[5]["path"] == []
    assert plain(out[6]["result"]).startswith("Revise los supuestos")
    assert plain(out[0]["detail"]).startswith("En 2030, la simulación da ")
    assert [y for y, _ in out[0]["path"]] == list(range(2027, 2037))
    # A comma and a point both read as decimals, and the minus sign too.
    assert compute_debt(data, text, CASES[4])["path"] == compute_debt(data, text, {"growth": "-1.0", "inflation": "4.5",
                                                                                   "extra": "2", "flows": "1.5"})["path"]


def test_the_section_builds_in_both_languages(tmp_path):
    from chilelatido.site.debt_simulator import debt_section

    write_inputs(tmp_path)
    d = Data(tmp_path / "series")
    for lang in (ES, EN):
        section = debt_section(d, F(lang))
        tool, figure = section.panels[0].charts
        assert tool.is_tool and tool.kind == "debt" and figure.id.endswith("chart-debt-sim")
        names = [s["name"] for s in figure.spec["series"]]
        assert tool.text["sim_name"] in names
        assert ";" not in section.panels[0].footnote + section.panels[0].reading + str(tool.result)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_script_gives_the_same_text_and_path(tmp_path):
    from chilelatido.site.debt_simulator import compute_debt

    data, es = words(tmp_path, ES)
    _, en = words(tmp_path / "en", EN)
    cases = [{"text": text, "inputs": c} for c in CASES for text in (es, en)]
    payload = tmp_path / "cases.json"
    payload.write_text(json.dumps({"data": data, "cases": cases}, ensure_ascii=False), encoding="utf-8")
    script = (
        "const t = require(process.argv[1]); const fs = require('fs');"
        "const p = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));"
        "const out = p.cases.map(c => { const r = t.compute('debt', p.data, c.text, c.inputs);"
        "  return {result: r.result.map(x => [x.text, !!x.strong]), detail: r.detail.map(x => [x.text, !!x.strong]),"
        "          path: r.path}; });"
        "process.stdout.write(JSON.stringify(out));")
    run = subprocess.run(["node", "-e", script, str(ROOT / "site" / "static" / "tools.js"), str(payload)],
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    for case, js in zip(cases, json.loads(run.stdout)):
        py = compute_debt(data, case["text"], case["inputs"])
        assert [list(p) for p in py["result"]] == js["result"], (case["inputs"], js)
        assert [list(p) for p in py["detail"]] == js["detail"], (case["inputs"], js)
        assert [[y, v] for y, v in py["path"]] == js["path"]
