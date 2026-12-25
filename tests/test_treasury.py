"""Offline tests for chilelatido.treasury. The feed is synthetic: written for the tests in the layout of Treasury's
daily par yield curve XML feed (Atom with OData properties), with made-up yields."""

from datetime import date

import pandas as pd
import pytest

from chilelatido import treasury


def entry(day: str, posted: str, y2: str, y10: str) -> str:
    return f"""<entry><id>x</id><title type="text"></title><updated>{posted}</updated>
<content type="application/xml"><m:properties>
<d:Id m:type="Edm.Int32">1</d:Id><d:NEW_DATE m:type="Edm.DateTime">{day}T00:00:00</d:NEW_DATE>
<d:BC_3MONTH m:type="Edm.Double">4.40</d:BC_3MONTH><d:BC_2YEAR m:type="Edm.Double">{y2}</d:BC_2YEAR>
<d:BC_5YEAR m:type="Edm.Double">4.80</d:BC_5YEAR><d:BC_10YEAR m:type="Edm.Double">{y10}</d:BC_10YEAR>
<d:BC_30YEAR m:type="Edm.Double">5.40</d:BC_30YEAR></m:properties></content></entry>"""


def feed(*entries: str) -> bytes:
    return ("""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"
 xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices"><title type="text">DailyTreasuryYieldCurveRateData</title>
<updated>2026-12-24T19:47:51Z</updated>""" + "".join(entries) + "</feed>").encode()


FEED = feed(entry("2026-12-23", "2026-12-23T20:45:00Z", "4.86", "5.03"),
            entry("2026-12-24", "2026-12-24T19:47:51Z", "4.85", "5.04"))


def test_the_feed_gives_each_day_its_yields_and_when_it_was_posted():
    frame = treasury.parse_feed(FEED)
    assert list(frame.index) == [pd.Timestamp("2026-12-23"), pd.Timestamp("2026-12-24")]
    assert frame.loc["2026-12-24", "10y"] == 5.04 and frame.loc["2026-12-24", "2y"] == 4.85
    assert frame.loc["2026-12-24", "posted"] == "2026-12-24T19:47:51Z"


def test_yields_out_of_range_are_refused():
    with pytest.raises(ValueError):
        treasury.parse_feed(feed(entry("2026-12-24", "2026-12-24T19:47:51Z", "48.5", "5.04")))


def test_this_month_and_the_one_before_are_read():
    assert treasury.months_to_read(date(2027, 1, 4)) == [date(2026, 12, 1), date(2027, 1, 1)]
    assert "field_tdr_date_value_month=202612" in treasury.feed_url(date(2026, 12, 1))


def test_fred_is_extended_only_with_the_days_it_lacks():
    fred = pd.Series([5.02, 5.0], index=pd.to_datetime(["2026-12-21", "2026-12-22"]))
    par = treasury.parse_feed(FEED)
    extended = treasury.extend(fred, par, "10y")
    assert list(extended.index.strftime("%m-%d")) == ["12-21", "12-22", "12-23", "12-24"]
    assert extended.loc["2026-12-22"] == 5.0  # FRED's own value is kept
    assert extended.iloc[-1] == 5.04


def test_merge_keeps_old_days_and_takes_new_ones():
    old = treasury.parse_feed(feed(entry("2026-12-22", "2026-12-22T20:45:00Z", "4.85", "5.02"),
                                   entry("2026-12-23", "2026-12-23T20:45:00Z", "4.80", "5.00")))
    merged = treasury.merge(old, treasury.parse_feed(FEED))
    assert list(merged.index.strftime("%d")) == ["22", "23", "24"]
    assert merged.loc["2026-12-23", "10y"] == 5.03
