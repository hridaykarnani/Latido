"""Offline tests for the EMBIG reader (chilelatido/bcrp.py). The BCRPData answers here are synthetic."""

import json

import pandas as pd
import pytest

from chilelatido.bcrp import api_url, parse, period_date, splice


def answer(codes_names, periods):
    return json.dumps({"config": {"title": "EMBIG", "series": [{"name": f"Spread - EMBIG {n} (pbs)"} for n in codes_names]},
                       "periods": [{"name": name, "values": values} for name, values in periods]})


def test_period_names():
    assert period_date("18.Dic.26") == pd.Timestamp("2026-12-18")
    assert period_date("01.Set.15") == pd.Timestamp("2015-09-01")  # the BCRP writes September "Set"
    assert period_date("28.May.99") == pd.Timestamp("1999-05-28")
    assert period_date("Dic26") is None


def test_parse_matches_codes_in_code_order_and_drops_empty_days():
    payload = answer(["Perú", "Chile"], [("17.Dic.26", ["136.2", "119.2"]), ("21.Dic.26", ["n.d.", "n.d."])])
    frame = parse(payload, ["PD43671XD", "PD43663XD"])  # asked Chile first; the answer comes in code order
    assert list(frame.columns) == ["PD43663XD", "PD43671XD"]
    assert frame.loc["2026-12-17", "PD43671XD"] == 119.2 and len(frame) == 1
    with pytest.raises(ValueError):
        parse(payload, ["PD43671XD"])


def test_splice_takes_old_codes_before_2016():
    new = pd.DataFrame({"PD43671XD": [257.67, 119.2]}, index=pd.to_datetime(["2016-01-04", "2026-12-18"]))
    old = pd.DataFrame({"PD38581XD": [250.0, 257.0]}, index=pd.to_datetime(["2015-12-30", "2016-01-04"]))
    frame = splice(new, old)
    assert list(frame["chile"]) == [250.0, 257.67, 119.2]


def test_api_url():
    assert api_url(["A", "B"], "2016-01-01", "2026-12-23").endswith("/A-B/json/2016-01-01/2026-12-23")
