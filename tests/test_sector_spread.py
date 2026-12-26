"""Offline tests for the breadth and dispersion of employment across sectors (Empleo, Por sector). Every series here
is synthetic, made up for the tests."""

import numpy as np
import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.site.sector_spread import KEYS, spread, spread_measures, spread_panel
from chilelatido.tidy import write_series

MONTHS = pd.date_range("2014-01-01", "2026-10-01", freq="MS")


def write_sectors(root, growth):
    """Each sector at 100 thousand in January 2014 growing at ``growth[key]`` % a year (0 for the rest), compounded
    monthly, so every 12-month change is exactly that rate."""
    years = np.arange(len(MONTHS)) / 12
    for key in KEYS:
        rate = growth.get(key, 0.0)
        level = (100.0 * (1 + rate / 100) ** years) if key != "commerce" else (300.0 * (1 + rate / 100) ** years)
        write_series(f"employed_sector_{key}", pd.Series(level, index=MONTHS), root)


def test_twenty_sectors_without_extraterritorial_bodies():
    assert len(KEYS) == 20 and "extraterritorial" not in KEYS and "households" in KEYS


def test_breadth_and_dispersion_follow_their_definitions(tmp_path):
    root = tmp_path / "series"
    # Commerce (300 of 2,200 thousand) falls 10%, manufacturing grows 5%, mining 20%, the rest are flat.
    write_sectors(root, {"commerce": -10.0, "manufacturing": 5.0, "mining": 20.0})
    frame = spread(Data(root))
    last = frame.iloc[-1]
    weights = np.array([300.0 if k == "commerce" else 100.0 for k in KEYS])
    # A year earlier the weights differ a little: each sector's level 12 months before the latest month.
    years = (len(MONTHS) - 13) / 12
    rates = {"commerce": -10.0, "manufacturing": 5.0, "mining": 20.0}
    before = np.array([w * (1 + rates.get(k, 0.0) / 100) ** years for k, w in zip(KEYS, weights)])
    g = np.array([rates.get(k, 0.0) for k in KEYS])
    w = before / before.sum()
    total = float((w * g).sum())
    assert abs(last["total"] - total) < 1e-9  # the weighted average of the sectors' growth is the total's
    assert last["grew"] == 2 and last["sectors"] == 20
    assert abs(last["breadth"] - (w[KEYS.index("manufacturing")] + w[KEYS.index("mining")]) * 100) < 1e-9
    assert abs(last["dispersion"] - np.sqrt((w * (g - total) ** 2).sum())) < 1e-9
    # The first 12-month change is in January 2015.
    assert frame.index[0] == pd.Timestamp("2015-01-01")
    m = spread_measures(Data(root))
    assert m["sector_grew"] == {"date": "2026-10-01", "value": 2.0}


def test_the_panel_reads_breadth_against_its_average_before_the_pandemic(tmp_path):
    root = tmp_path / "series"
    # Mining's 20% a year makes it a larger share over time: breadth rises and dispersion with it.
    write_sectors(root, {"commerce": -10.0, "manufacturing": 5.0, "mining": 20.0})
    frame = spread(Data(root))
    base = frame[(frame.index >= "2014-03-01") & (frame.index <= "2019-12-01")]
    for lang in (ES, EN):
        f = F(lang)
        panel = spread_panel(Data(root), f)
        breadth, dispersion = panel.charts[0].views
        assert breadth.spec["refs"] == [{"name": "", "value": 50}]
        assert [s["name"] for s in breadth.spec["series"]][1] == ("Sectores que crecieron, % de los veinte" if lang == ES
                                                                  else "Sectors that grew, % of the twenty")
        now, average = f.pct(frame["breadth"].iloc[-1], 0), f.pct(base["breadth"].mean(), 0)
        recent = f.pct(frame["breadth"].tail(3).mean(), 0)
        d_now, d_base = f.num(frame["dispersion"].iloc[-1], 1), f.num(base["dispersion"].mean(), 1)
        assert frame["dispersion"].iloc[-1] > base["dispersion"].mean()
        if lang == ES:
            assert panel.reading == (
                f"En ago–oct 2026, frente a un año antes, el empleo creció en 2 de los 20 sectores, que pesan {now} del "
                f"empleo. En los últimos tres meses esa proporción promedió {recent}, frente a {average} entre 2014 y "
                f"2019. La dispersión del crecimiento entre sectores fue de {d_now} puntos, más que su promedio de "
                f"2014–2019 ({d_base}).")
            # The chart shows three-month averages, so it starts two months after the first 12-month change.
            assert breadth.table_rows[-1][0] != "" and len(breadth.spec["series"][0]["t"]) == len(frame) - 2
            assert dispersion.spec["refs"][0]["name"] == "Promedio 2014–2019"
        else:
            assert panel.reading.startswith(f"In Aug–Oct 2026, against a year earlier, employment grew in 2 of the 20 "
                                            f"sectors, which make up {now} of employment. Over the last three months that "
                                            f"share averaged {recent}, against {average} from 2014 to 2019.")
