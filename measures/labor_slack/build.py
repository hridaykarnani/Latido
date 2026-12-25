"""Labor market slack gauges: each as standard deviations from its average of the twelve months to September 2019,
the standard deviation taken over its monthly values since 2010 leaving out March 2020 to December 2021, with signs set
so that positive means a tighter market.

- prime_employment: employed over population aged 25 to 54 (data/ine/ene_ages.csv, groups 25-34, 35-44, 45-54),
  seasonally adjusted by STL on the rate (period 12, seasonal 23, robust);
- unemployment: INE's seasonally adjusted rate, sign flipped;
- su4: SU4 underutilization (data/ine/ene_underutilization.csv), seasonally adjusted the same way, sign flipped;
- ads: job ads per unemployed (iali, 3-month average, over employed_sa x u / (100 - u)), 2019 average = 100."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
from statsmodels.tsa.seasonal import STL  # noqa: E402

from _common import entry, series  # noqa: E402


def stl(s: pd.Series) -> pd.Series:
    s = s.dropna().sort_index().asfreq("MS").interpolate(limit_area="inside")
    return s - STL(s.astype(float), period=12, seasonal=23, robust=True).fit().seasonal


def standardized(s: pd.Series, sign: int) -> pd.Series:
    s = s.dropna()
    if s.empty:
        return s
    base = s[(s.index > "2018-09-01") & (s.index <= "2019-09-01")].mean()
    keep = s[(s.index >= "2010-01-01") & ~((s.index >= "2020-03-01") & (s.index <= "2021-12-01"))]
    return sign * (s - base) / keep.std()


def build(root: Path) -> dict:
    out = {}
    ages = Path(root) / "ine" / "ene_ages.csv"
    if ages.exists():
        a = pd.read_csv(ages, parse_dates=["month"])
        a = a[a["age"].isin(["25-34", "35-44", "45-54"])].groupby("month")[["employed", "population"]].sum()
        z = standardized(stl(a["employed"] / a["population"] * 100), 1) if len(a) >= 48 else pd.Series(dtype=float)
        if not z.empty:
            out["slack_prime_employment"] = entry(z.index[-1], z.iloc[-1])
    u = series(root, "unemployment")
    if not u.empty:
        z = standardized(u, -1)
        if not z.empty:
            out["slack_unemployment"] = entry(z.index[-1], z.iloc[-1])
    under = Path(root) / "ine" / "ene_underutilization.csv"
    if under.exists():
        su4 = pd.read_csv(under, parse_dates=["month"]).set_index("month")["su4"]
        z = standardized(stl(su4), -1) if len(su4) >= 48 else pd.Series(dtype=float)
        if not z.empty:
            out["slack_su4"] = entry(z.index[-1], z.iloc[-1])
    ads, employed = series(root, "iali"), series(root, "employed_sa")
    if not ads.empty and not employed.empty and not u.empty:
        f = pd.concat([ads.rolling(3, min_periods=3).mean(), employed, u], axis=1, keys=["a", "e", "u"], sort=True).dropna()
        ratio = f["a"] / (f["e"] * f["u"] / (100 - f["u"]))
        ratio = ratio / ratio[ratio.index.year == 2019].mean() * 100
        z = standardized(ratio, 1)
        if not z.empty:
            out["slack_ads"] = entry(z.index[-1], z.iloc[-1])
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=1))
