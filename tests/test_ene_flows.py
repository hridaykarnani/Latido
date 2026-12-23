"""Offline tests for chilelatido.ene_flows. Every database here is synthetic."""

import pandas as pd

from chilelatido.ene_flows import parse_title, pick_pairs, quarter_end, read_ene_csv, stock_rates, transitions


def synthetic_csv(rows, sep=";"):
    head = sep.join(["ano_trimestre", "mes_central", "idrph", "edad", "activ", "fact_cal"])
    lines = [head] + [sep.join(str(v) for v in row) for row in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_titles_and_dates():
    assert parse_title("ENE 2026 09 ASO") == (2026, 9) and parse_title("ENE 2025 12 NDE") == (2025, 12)
    assert parse_title("Libro de Códigos") is None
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
