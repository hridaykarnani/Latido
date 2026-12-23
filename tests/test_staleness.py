"""Offline test for scripts/check_staleness.py. The metadata is synthetic."""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_staleness import limit_for, stale  # noqa: E402


def test_stale_series_are_flagged_by_their_own_lags():
    meta = pd.DataFrame([  # synthetic
        {"key": "tpm", "frequency": "DAILY", "last_date": "2026-12-22"},
        {"key": "usd_observed", "frequency": "DAILY", "last_date": "2026-11-30"},
        {"key": "imacec", "frequency": "MONTHLY", "last_date": "2026-10-01"},
        {"key": "cpi_w01", "frequency": "MONTHLY", "last_date": "2024-01-01"},
        {"key": "gdp_r13", "frequency": "QUARTERLY", "last_date": "2026-04-01"},
        {"key": "imacon", "frequency": "MONTHLY", "last_date": "2026-03-01"},
    ])
    late = stale(meta, pd.Timestamp("2026-12-23"))
    assert [row[0] for row in late] == ["usd_observed", "imacon"]
    assert limit_for("cpi_w01", "MONTHLY") is None and limit_for("eof_cpi", "DAILY") == 45
    assert limit_for("gdp_r13", "QUARTERLY") == 210 and limit_for("gdp_q", "QUARTERLY") == 200
