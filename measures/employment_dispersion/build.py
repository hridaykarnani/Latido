"""Breadth and dispersion of employment growth across sectors: INE's employed persons by sector (the ENE's sections
of economic activity of the place of work, moving quarters, BDE keys employed_sector_<key>), twenty sectors without
extraterritorial bodies, each moving quarter against the same one a year earlier.

- total: growth of the twenty sectors' employment together, %;
- breadth: the share of employment a year earlier in sectors whose employment grew, %;
- grew: how many of the twenty grew;
- dispersion (Lilien, 1982): sqrt(sum_i w_i (g_i - g)^2), w_i each sector's share a year earlier, g the total's growth."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import benchmark, entry, series  # noqa: E402

SECTORS = ["agriculture", "mining", "manufacturing", "electricity", "water", "construction", "commerce", "transport",
           "accommodation", "information", "finance", "real_estate", "professional", "administrative",
           "public_administration", "education", "health", "arts", "other_services", "households"]


def table(root: Path) -> pd.DataFrame:
    """Employment by sector, months with all twenty."""
    parts = {key: series(root, f"employed_sector_{key}") for key in SECTORS}
    if any(s.empty for s in parts.values()):
        return pd.DataFrame()
    return pd.DataFrame(parts).dropna()


def measures(root: Path) -> pd.DataFrame:
    e = table(root)
    if e.empty:
        return pd.DataFrame()
    rows = {}
    for when in e.index:
        before = when - pd.DateOffset(years=1)
        if before not in e.index:
            continue
        now, then = e.loc[when].to_numpy(), e.loc[before].to_numpy()
        g = (now / then - 1) * 100
        w = then / then.sum()
        total = (now.sum() / then.sum() - 1) * 100
        rows[when] = {"total": total, "breadth": float(w[g > 0].sum() * 100), "grew": float((g > 0).sum()),
                      "dispersion": float(np.sqrt((w * (g - total) ** 2).sum()))}
    return pd.DataFrame.from_dict(rows, orient="index").sort_index()


def build(root: Path) -> dict:
    m = measures(root)
    if m.empty:
        return {}
    when = m.index[-1]
    out = {f"sector_{column}": entry(when, m.loc[when, column]) for column in ("total", "breadth", "grew", "dispersion")}
    out["sector_breadth_3m"] = entry(when, m["breadth"].iloc[-3:].mean())  # the chart's three-month average
    return out


def benchmarks(root: Path) -> list:
    # INE's employment bulletin for August-October 2026 (No. 337, November 27, 2026): the 12-month change of the
    # employed in each sector, as INE and the press reported it.
    e = table(root)
    when = pd.Timestamp("2026-10-01")
    before = when - pd.DateOffset(years=1)
    if e.empty or when not in e.index or before not in e.index:
        return []
    published = {"transport": ("Transporte", "Transport", 8.3), "education": ("Enseñanza", "Education", 5.3),
                 "construction": ("Construcción", "Construction", 4.3),
                 "information": ("Información y comunicaciones", "Information and communications", -18.9),
                 "other_services": ("Otros servicios", "Other services", -11.5),
                 "manufacturing": ("Industria manufacturera", "Manufacturing", -4.7),
                 "finance": ("Finanzas y seguros", "Finance and insurance", -11.4)}
    out = []
    for key, (es, en, value) in published.items():
        ours = (e.loc[when, key] / e.loc[before, key] - 1) * 100
        out.append(benchmark(f"Ocupados en {es.lower()}, ago–oct 2026, variación en 12 meses (boletín de empleo del INE)",
                             f"Employed in {en.lower()}, Aug–Oct 2026, 12-month change (INE's employment bulletin)",
                             entry(when, ours), entry(when, value), 0.05))
    return out


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2] / "data"
    print(json.dumps({"build": build(root), "benchmarks": benchmarks(root)}, indent=1, ensure_ascii=False))
