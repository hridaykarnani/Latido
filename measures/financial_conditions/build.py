"""Financial conditions index: twelve indicators in four channels, monthly since 1997, rebuilt with plain pandas and
numpy from the committed files, without the site's code.

Indicators (a higher value is tighter):
- monetary policy: TPM monthly average less the EEE's expected TPM 23 months ahead (the month's survey); the real TPM
  (the TPM itself until July 2001, then less the EEE's expected inflation 11 months ahead, the last survey carried)
  less the long real rate (the 8-year PRC until the month before the 10-year BCU's first month, then the BCU's monthly
  average);
- bank credit: minus the average of the lending survey's four approval-standards indicators (each quarter's value in
  its three months), and the mortgage rate (UF) less the 10-year BCU, monthly averages;
- local markets: the log of the EMBIG Chile's monthly average; the 5-year BCP's monthly average less the 5-year
  Treasury's (FRED's DGS5, with the Treasury par curve's 5-year yield on the days after FRED's last); minus the IPSA's
  real change over 12 months (the
  Banco Central's monthly average, and after its last month the CMF fund's value on its trading days, scaled so
  each month the Banco Central has averages the same as the Banco Central's and the last factor kept, averaged by
  month; deflated by the CPI index from cpi_var_hist, carried two months); the log of the observed dollar's annualized
  realized volatility (standard deviation of daily log changes within the month, months with at least ten changes,
  from September 1999); the multilateral exchange rate's (TCM) monthly average, change over 12 months;
- external: the excess bond premium, the OFR stress index's monthly average and the Fed's broad dollar index, change
  over 12 months (DTWEXBGS, and DTWEXB scaled to meet it in its first month before it).

Daily series are cut at the market day: the latest day of the EMBIG Chile, the 10-year BCU and the OFR index. The
latest month is that day's month if the EMBIG has at least five days in it up to then (else the month before), and it
is partial when the day is before the month's last weekday. Each indicator is a z-score with its mean and standard
deviation over the full months from January 1997 (the partial month left out). Past its last value, an indicator
carries it for up to three months (five for the survey) through the latest month. A channel averages the z-scores it
has each month and is divided by the standard deviation of that average over the full months. The index averages the
channels it has (at least three) and is divided by the standard deviation of that average over the full months.

Also checked: the correlation with the IMF's index for Chile (data/imf/fci_chile.csv, the April 2017 GFSR's Figure
3.2, January 1999 to June 2016) over their full months in common, in levels and in 12-month changes.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import entry, series  # noqa: E402

FIRST = pd.Timestamp("1997-01-01")
FLOAT = pd.Timestamp("1999-09-01")
NOMINAL = pd.Timestamp("2001-08-01")
CHANNELS = {"stance": ["policy_gap", "real_slope"], "credit": ["lending_standards", "mortgage_spread"],
            "local": ["embig", "sov_spread", "ipsa", "fx_vol", "fx_change"], "external": ["ebp", "ofr", "dollar"]}
QUARTERLY = {"lending_standards"}


def csv(path: Path, column: str) -> pd.Series:
    if not path.exists():
        return pd.Series(dtype=float)
    frame = pd.read_csv(path, parse_dates=["date"])
    if column not in frame:
        return pd.Series(dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").set_axis(frame["date"]).dropna().sort_index()


def by_month(s: pd.Series, how: str = "mean") -> pd.Series:
    if s.empty:
        return s
    g = s.groupby(s.index.to_period("M"))
    out = g.mean() if how == "mean" else g.last()
    return out.set_axis(out.index.to_timestamp())


def yoy(s: pd.Series) -> pd.Series:
    """% change against the same month a year earlier (by date, not position)."""
    earlier = s.set_axis(s.index + pd.DateOffset(months=12))
    return (100 * (s / earlier.reindex(s.index) - 1)).dropna()


def ipsa_monthly(root: Path, cut) -> pd.Series:
    official = by_month(series(root, "ipsa"))
    fund = csv(root / "cmf" / "ipsa_fund.csv", "value")
    if fund.empty or official.empty:
        return official
    weekdays = fund[fund.index.dayofweek < 5]
    moved = (weekdays.pct_change() * 100).abs()
    days = weekdays[(moved >= 0.003) | moved.isna()]
    months = days.index.to_period("M")
    factors = (official.set_axis(official.index.to_period("M")) / days.groupby(months).mean()).dropna()
    factor = pd.Series(months.map(factors), index=days.index, dtype=float).ffill()
    estimate = by_month(cut((days * factor).dropna()))
    return pd.concat([official, estimate[estimate.index > official.index[-1]]]).sort_index()


def indicators(root: Path) -> tuple[pd.DataFrame, pd.Timestamp]:
    root = Path(root)
    embig_daily = csv(root / "bcrp" / "embig.csv", "chile")
    ofr_daily = csv(root / "global" / "ofr_fsi.csv", "fsi")
    bcu_daily = series(root, "bcu_10y")
    day = max(s.index.max() for s in (embig_daily, bcu_daily, ofr_daily) if not s.empty)

    def cut(s: pd.Series) -> pd.Series:
        return s[s.index <= day]

    tpm = by_month(cut(series(root, "tpm")))
    expected_tpm = by_month(series(root, "eee_tpm_23m"), "last")
    expected_infl = by_month(series(root, "eee_infl_11m"), "last")
    real_tpm = tpm.copy()
    later = real_tpm.index >= NOMINAL
    real_tpm[later] = tpm[later] - expected_infl.reindex(tpm.index).ffill()[later]
    bcu = by_month(cut(bcu_daily))
    prc = by_month(series(root, "prc_8y"))
    long_real = pd.concat([prc[prc.index < bcu.index[0]], bcu]).sort_index()

    segments = pd.concat([series(root, f"bls_standards_{g}") for g in ("consumer", "mortgage", "large", "sme")], axis=1)
    quarterly = -segments.mean(axis=1, skipna=False).dropna()
    standards = pd.Series({q + pd.DateOffset(months=k): v for q, v in quarterly.items() for k in range(3)}).sort_index()

    cpi = (1 + series(root, "cpi_var_hist") / 100).cumprod()
    cpi = cpi.set_axis(cpi.index.to_period("M").to_timestamp())
    cpi = cpi.reindex(cpi.index.union(pd.date_range(cpi.index[-1], periods=3, freq="MS"))).ffill()
    ipsa = ipsa_monthly(root, cut)

    usd = cut(series(root, "usd_observed"))
    changes = np.log(usd).diff().dropna()
    g = changes.groupby(changes.index.to_period("M"))
    vol = (g.std() * np.sqrt(252) * 100)[g.count() >= 10]
    vol = vol.set_axis(vol.index.to_timestamp())

    us5 = csv(root / "fred" / "dgs5.csv", "value")
    par5 = csv(root / "treasury" / "par_yields.csv", "5y")
    if not us5.empty and not par5.empty:
        us5 = pd.concat([us5, par5[par5.index > us5.index[-1]]]).sort_index()

    broad = by_month(cut(csv(root / "fred" / "dtwexbgs.csv", "value")))
    goods = by_month(cut(csv(root / "fred" / "dtwexb.csv", "value")))
    start = broad.index[0]
    dollar = pd.concat([goods[goods.index < start] * (broad[start] / goods[start]), broad]).sort_index()

    natural = pd.DataFrame({
        "policy_gap": (tpm - expected_tpm.reindex(tpm.index)).dropna(),
        "real_slope": (real_tpm - long_real.reindex(real_tpm.index)).dropna(),
        "lending_standards": standards,
        "mortgage_spread": (by_month(series(root, "rate_housing_rm")) - bcu).dropna(),
        "embig": by_month(cut(embig_daily)),
        "sov_spread": (by_month(cut(series(root, "bcp_5y"))) - by_month(cut(us5))).dropna(),
        "ipsa": yoy(ipsa / cpi.reindex(ipsa.index)),
        "fx_vol": vol[vol.index >= FLOAT],
        "fx_change": yoy(by_month(cut(series(root, "tcm")))),
        "ebp": by_month(csv(root / "global" / "ebp.csv", "ebp")),
        "ofr": by_month(cut(ofr_daily)),
        "dollar": yoy(dollar),
    }).sort_index()
    return natural, day


def index(root: Path):
    natural, day = indicators(root)
    month = pd.Timestamp(day.year, day.month, 1)
    embig = csv(Path(root) / "bcrp" / "embig.csv", "chile")
    have = ((embig.index >= month) & (embig.index <= day)).sum()
    latest = month if have >= 5 else month - pd.DateOffset(months=1)
    weekdays = pd.date_range(month, month + pd.offsets.MonthEnd(0), freq="B")
    partial = bool(latest == month and day < weekdays[-1])
    natural = natural[(natural.index >= FIRST) & (natural.index <= latest)]
    signed = natural.copy()
    signed["embig"] = np.log(signed["embig"])
    signed["fx_vol"] = np.log(signed["fx_vol"])
    signed["ipsa"] = -signed["ipsa"]
    full = signed[signed.index < latest] if partial else signed
    z = ((signed - full.mean()) / full.std()).reindex(pd.date_range(signed.index[0], latest, freq="MS"))
    for col in z.columns:
        last = z[col].last_valid_index()
        reach = 5 if col in QUARTERLY else 3
        after = (z.index > last) & (z.index <= last + pd.DateOffset(months=reach))
        z.loc[after, col] = z.loc[last, col]
    in_full = z.index < latest if partial else np.full(len(z), True)
    parts = {}
    for name, cols in CHANNELS.items():
        avg = z[cols].mean(axis=1)
        parts[name] = avg / avg[in_full].std()
    parts = pd.DataFrame(parts)
    count = parts.notna().sum(axis=1)
    avg = parts.mean(axis=1).where(count >= 3)
    scale = avg[in_full].std()
    fci = (avg / scale).dropna()
    channels = parts.div(count, axis=0).div(scale).reindex(fci.index)
    return fci, channels, latest, partial


def build(root: Path) -> dict:
    try:
        fci, channels, latest, partial = index(Path(root))
    except (ValueError, KeyError, IndexError):
        return {}
    out = {"fci_latest": entry(latest, fci.get(latest))}
    for name in CHANNELS:
        out[f"fci_{name}"] = entry(latest, channels.loc[latest, name])
    for when in ("1998-10-01", "2008-12-01", "2020-04-01", "2022-11-01"):
        out[f"fci_{when[:7].replace('-', '_')}"] = entry(when, fci.get(pd.Timestamp(when)))
    full = fci[fci.index < latest] if partial else fci
    out["fci_full_months_mean"] = entry(full.index[-1], full.mean())
    # The IMF's index for Chile (April 2017 GFSR, Figure 3.2): correlation over the full months in common, in levels and
    # in 12-month changes.
    imf = csv(Path(root) / "imf" / "fci_chile.csv", "fci")
    common = pd.DataFrame({"latido": full, "imf": imf}).dropna()
    if len(common) >= 60:
        changes = (common - common.shift(12)).dropna()
        out["fci_imf_corr"] = entry(imf.index[-1], common["latido"].corr(common["imf"]))
        out["fci_imf_corr_12m"] = entry(imf.index[-1], changes["latido"].corr(changes["imf"]))
    return {k: v for k, v in out.items() if v is not None}


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root)}, indent=1, ensure_ascii=False))
