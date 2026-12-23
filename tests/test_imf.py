"""Offline tests for the IMF World Economic Outlook reader. Every answer below is synthetic, made up for the tests."""

import json

import pytest

from chilelatido import imf


def test_groups_are_found_by_label_with_the_known_code_as_fallback():
    groups = {"ADVEC": {"label": "Advanced economies"}, "XWLD": {"label": "World"}}
    regions = {"WHQ": {"label": "Latin America and the Caribbean"}}
    found = imf.group_codes([groups, regions])
    assert found["WLD"] == "XWLD" and found["LAC"] == "WHQ" and found["AE"] == "ADVEC"
    assert found["EA"] == "EURO"  # no label matched: the known code


def test_values_by_year_and_economy():
    payload = json.dumps({"values": {"NGDP_RPCH": {
        "CHL": {"1980": 8.0, "2025": 2.5, "2026": -0.4, "2031": 2.4},
        "WEOWORLD": {"2025": 3.2, "2026": 3.0},
        "FOO": {"2025": 1.0},
    }}})
    frame = imf.parse_values(payload, "NGDP_RPCH", {"CHL": "CHL", "WLD": "WEOWORLD", "PER": "PER"}, -60, 100)
    assert list(frame.columns) == ["CHL", "WLD"] and frame.loc[2026, "CHL"] == -0.4
    assert frame.index.name == "year" and frame.index[0] == 1980


def test_values_outside_the_plausible_range_are_refused():
    payload = json.dumps({"values": {"LUR": {"CHL": {"2025": 850.0}}}})
    with pytest.raises(ValueError, match="outside"):
        imf.parse_values(payload, "LUR", {"CHL": "CHL"}, 0, 60)


def test_an_answer_without_chile_is_refused():
    payload = json.dumps({"values": {"LUR": {"USA": {"2025": 4.0}}}})
    with pytest.raises(ValueError, match="Chile"):
        imf.parse_values(payload, "LUR", {"CHL": "CHL", "USA": "USA"}, 0, 60)


def test_edition_and_first_projection_year():
    v2 = json.dumps({"indicators": {"NGDP_RPCH": {"source": "World Economic Outlook (October 2026)",
                                                  "projection-year": 2026}}})
    v1 = json.dumps({"indicators": {"NGDP_RPCH": {"source": "World Economic Outlook (April 2027)"}}})
    assert imf.edition(v2) == ("October 2026", 2026)
    assert imf.edition(v1) == ("April 2027", 2027)  # no projection year: the edition's
    assert imf.edition_name(True, "October 2026") == "octubre de 2026"


def test_every_economy_has_names_and_a_picker_group():
    groups = {g for g, *_ in imf.PICKER_GROUPS}
    codes = [c for c, *_ in imf.COUNTRIES]
    assert len(codes) == len(set(codes)) and set(imf.DEFAULT) <= set(codes)
    assert all(g in groups and es and en for _, _, es, en, g in imf.COUNTRIES)
    assert all(code in imf.GROUP_LABELS for code, imf_code, *_ in imf.COUNTRIES if imf_code is None)
