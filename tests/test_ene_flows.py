"""Offline tests for chilelatido.ene_flows. Every database here is synthetic."""

import pandas as pd

from chilelatido.ene_flows import parse_title, pick_pairs, quarter_end, read_ene_csv, stock_rates, transitions


def synthetic_csv(rows, sep=";"):
    head = sep.join(["ano_trimestre", "mes_central", "idrph", "edad", "activ", "fact_cal"])
    lines = [head] + [sep.join(str(v) for v in row) for row in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_titles_and_dates():
    assert parse_title("ENE 2026 09 ASO") == (2026, 9) and parse_title("ENE 2025 12 NDE") == (2025, 12)
    assert parse_title("Libro de Códigos") is None and parse_title("ENE_2020_02_DEF") == (2020, 2)
    assert quarter_end(2026, 9) == pd.Timestamp("2026-10-01") and quarter_end(2025, 12) == pd.Timestamp("2026-01-01")


def test_read_detects_separator_and_decimal_comma():
    frame = read_ene_csv(synthetic_csv([[2026, 9, "101", 30, 1, "120,5"], [2026, 9, "102", 12, 3, "80,0"]]))
    assert list(frame["idrph"]) == ["101", "102"] and frame["fact_cal"].tolist() == [120.5, 80.0]
    comma = read_ene_csv(synthetic_csv([[2026, 9, "101", 30, 2, "1.5"]], sep=","))
    assert comma["activ"].tolist() == [2] and comma["fact_cal"].tolist() == [1.5]


def test_transitions_weight_the_first_quarter():
    # Synthetic: four employed (weights 1, 1, 1, 1), one loses the job; two unemployed (weights 2, 2), one finds work;
    # a 14-year-old is left out; one employed person is not found three months later.
    before = read_ene_csv(synthetic_csv([
        [2026, 6, "a", 30, 1, 1], [2026, 6, "b", 40, 1, 1], [2026, 6, "c", 50, 1, 1], [2026, 6, "d", 35, 1, 1],
        [2026, 6, "e", 25, 2, 2], [2026, 6, "f", 28, 2, 2], [2026, 6, "g", 14, 3, 5], [2026, 6, "h", 45, 1, 1]]))
    after = read_ene_csv(synthetic_csv([
        [2026, 9, "a", 30, 2, 1], [2026, 9, "b", 40, 1, 1], [2026, 9, "c", 50, 1, 1], [2026, 9, "d", 35, 1, 1],
        [2026, 9, "e", 25, 1, 2], [2026, 9, "f", 28, 2, 2], [2026, 9, "g", 15, 1, 5]]))
    out = transitions(before, after)
    assert out["e_to_u"] == 25.0 and out["u_to_e"] == 50.0 and out["e_to_n"] == 0.0
    assert out["people_matched"] == 6 and round(out["matched_share"], 4) == round(8 / 9 * 100, 4)
    assert round(stock_rates(before)["unemployment_rate"], 4) == round(4 / 9 * 100, 4)


def test_pairs_are_three_months_apart():
    files = {(2025, m): f"u{m}" for m in range(1, 13)} | {(2026, m): f"v{m}" for m in range(1, 10)}
    pairs = pick_pairs(files, quarters=3)
    assert pairs[-1] == ((2026, 6), (2026, 9))  # the latest pair
    assert ((2025, 11), (2026, 2)) in pairs and ((2026, 5), (2026, 8)) in pairs and len(pairs) == 4


def test_flows_section_reads_the_latest_pair(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import ES, F
    from chilelatido.site.labor_panels import flows_section

    ine = tmp_path / "ine"
    ine.mkdir()
    pd.DataFrame([  # synthetic rates, %
        {"month": "2025-10-01", "from_month": "2025-07-01", "e_to_u": 2.0, "e_to_n": 4.0, "u_to_e": 40.0, "u_to_n": 20.0,
         "n_to_e": 5.0, "n_to_u": 3.0, "matched_share": 80.0, "people_matched": 50000},
        {"month": "2026-10-01", "from_month": "2026-07-01", "e_to_u": 2.6, "e_to_n": 4.4, "u_to_e": 35.0, "u_to_n": 21.0,
         "n_to_e": 4.5, "n_to_u": 3.5, "matched_share": 79.0, "people_matched": 49000},
    ]).to_csv(ine / "ene_flows.csv", index=False)
    (tmp_path / "series").mkdir()
    section = flows_section(Data(tmp_path / "series"), F(ES))
    assert section.panels[0].reading == (
        "Entre may–jul 2026 y ago–oct 2026, 2,6% de los ocupados quedó desocupado y 4,4% salió de la fuerza de trabajo, "
        "mientras 35,0% de los desocupados encontró empleo. Del trimestre may–jul 2026 al ago–oct 2026, 2,6% de los "
        "ocupados quedó desocupado, frente a 2,0% en el mismo período de 2025, y 35,0% de los desocupados encontró empleo, "
        "frente a 40,0%.")


def test_transitions_by_sex():
    before = read_ene_csv(b"idrph;edad;activ;fact_cal;sexo\nw1;30;2;1;2\nw2;30;2;1;2\nm1;30;2;1;1\n")  # synthetic
    after = read_ene_csv(b"idrph;edad;activ;fact_cal;sexo\nw1;30;1;1;2\nw2;30;2;1;2\nm1;30;2;1;1\n")
    assert transitions(before, after, sex=2)["u_to_e"] == 50.0 and transitions(before, after, sex=1)["u_to_e"] == 0.0


def test_rake_matches_both_margins():
    import numpy as np

    from chilelatido.ene_flows import rake

    counts = np.array([[90.0, 3.0, 7.0], [30.0, 50.0, 0.0], [8.0, 4.0, 88.0]])  # synthetic
    rows, columns = np.array([100.0, 10.0, 90.0]), np.array([210.0, 20.0, 170.0])  # columns: a population twice as large
    table = rake(counts, rows, columns)
    assert np.allclose(table.sum(axis=1), rows) and np.allclose(table.sum(axis=0), columns / 2)
    assert table[1, 2] == 0.0  # an empty cell stays empty


def test_margin_adjustment_reproduces_the_second_quarter():
    import numpy as np

    # Synthetic: ten employed and four unemployed; two of the unemployed are not found again, which leaves the matched
    # sample with too few unemployed. The second quarter (full sample) has nine employed and five unemployed.
    rows = [[f"e{k}", 30, 1, 1] for k in range(10)] + [[f"u{k}", 30, 2, 1] for k in range(4)]
    before = read_ene_csv(synthetic_csv([[2026, 6] + r for r in rows]))
    later = ([[f"e{k}", 30, 1 if k < 8 else 2, 1] for k in range(10)] + [["u0", 30, 1, 1], ["u1", 30, 2, 1]]
             + [["x0", 30, 2, 1], ["x1", 30, 2, 1]])  # x0 and x1 are new to the sample
    after = read_ene_csv(synthetic_csv([[2026, 9] + r for r in later]))
    out = transitions(before, after)
    assert out["e_to_u"] == 20.0 and out["u_to_e"] == 50.0  # raw: 2 of 10 employed, 1 of 2 matched unemployed
    first = np.array([10.0, 4.0])
    stay_e = 100 - out["e_to_u_adj"] - out["e_to_n_adj"]
    implied_u = first[0] * out["e_to_u_adj"] + first[1] * (100 - out["u_to_e_adj"] - out["u_to_n_adj"])
    implied_e = first[0] * stay_e + first[1] * out["u_to_e_adj"]
    assert round(implied_u / (implied_u + implied_e) * 100, 6) == round(5 / 14 * 100, 6)  # the second quarter's rate


def test_flows_section_prefers_adjusted_rates(tmp_path):
    from chilelatido.site.data import Data
    from chilelatido.site.fmt import EN, F
    from chilelatido.site.labor_panels import flows_section

    ine = tmp_path / "ine"
    ine.mkdir()
    base = {"month": "2026-10-01", "from_month": "2026-07-01", "e_to_u": 2.6, "e_to_n": 4.4, "u_to_e": 35.0,
            "u_to_n": 21.0, "n_to_e": 4.5, "n_to_u": 3.5, "matched_share": 69.0, "people_matched": 49000}
    adjusted = {f"{k}_adj": v + 1 for k, v in base.items() if "_to_" in k}  # synthetic
    pd.DataFrame([base | adjusted]).to_csv(ine / "ene_flows.csv", index=False)
    (tmp_path / "series").mkdir()
    panel = flows_section(Data(tmp_path / "series"), F(EN)).panels[0]
    assert panel.reading.startswith("Between May–Jul 2026 and Aug–Oct 2026, 3.6% of the employed became unemployed")
    assert "margin-adjusted" in panel.footnote


def test_pairs_with_almost_no_matches_are_left_out():
    from chilelatido.ene_flows import with_adjusted

    table = pd.DataFrame([  # synthetic: the second pair matched almost nobody
        {"month": "2019-12-01", "matched_share": 69.0, "e_to_u": 3.0, "e_to_n": 7.0, "u_to_e": 43.0, "n_to_e": 11.0},
        {"month": "2020-03-01", "matched_share": 0.4, "e_to_u": 0.0, "e_to_n": 39.0, "u_to_e": 0.0, "n_to_e": 0.0},
    ])
    kept, adjusted = with_adjusted(table)
    assert list(kept["month"]) == ["2019-12-01"] and adjusted is False
