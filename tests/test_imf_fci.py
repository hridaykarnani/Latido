"""The IMF's financial conditions index for Chile, read from the April 2017 GFSR's figure data (chilelatido.imf).

The fixtures are synthetic: they copy the layout of the IMF's CSV (a title, a block per economy with its name, a row
of months and a row "FCI"), not its numbers.
"""

import pandas as pd
import pytest

from chilelatido.imf import parse_gfsr_fci


def layout(chile_months: list[str], chile_values: list[str]) -> str:
    """A synthetic CSV in the figure's layout: Russia, then Chile, then the Netherlands."""
    other = [m.strftime("%b-%y") for m in pd.date_range("1997-01-01", periods=130, freq="MS")]
    pad = "," * 3
    lines = [
        "Figure 3.2. Selected Advanced and Emerging Market Economies: Financial Conditions Indices" + pad,
        "(Standard deviations)" + pad, pad, pad,
        "1. Russia" + pad, "," + ",".join(other), "FCI," + ",".join("0.5" for _ in other), pad, pad,
        "3. Chile" + pad, "," + ",".join(chile_months), "FCI," + ",".join(chile_values), pad, pad,
        "4. Netherlands" + pad, "," + ",".join(other), "FCI," + ",".join("-1.0" for _ in other),
    ]
    return "\n".join(lines) + "\n"


def months(n: int, start: str = "1999-01-01") -> list[str]:
    return [m.strftime("%b-%y") for m in pd.date_range(start, periods=n, freq="MS")]


def test_reads_chile_block_only():
    text = layout(months(150), [f"{0.01 * k:.3f}" for k in range(150)])
    s = parse_gfsr_fci(text.encode("utf-8-sig"))
    assert len(s) == 150 and s.index[0] == pd.Timestamp("1999-01-01") and s.index[-1] == pd.Timestamp("2011-06-01")
    assert s.iloc[0] == 0 and s.iloc[-1] == pytest.approx(1.49)  # Chile's values, not its neighbors' 0.5 or -1.0


def test_refuses_broken_layouts():
    with pytest.raises(ValueError, match="no block"):
        parse_gfsr_fci(layout(months(150), ["0.1"] * 150).replace("3. Chile", "3. Peru"))
    with pytest.raises(ValueError, match="months but"):
        parse_gfsr_fci(layout(months(150), ["0.1"] * 149))
    skipped = months(150)
    skipped[10] = "Jan-30"
    with pytest.raises(ValueError, match="consecutive"):
        parse_gfsr_fci(layout(skipped, ["0.1"] * 150))
    with pytest.raises(ValueError, match="out of range"):
        parse_gfsr_fci(layout(months(150), ["0.1"] * 149 + ["25"]))
    with pytest.raises(ValueError, match="too few"):
        parse_gfsr_fci(layout(months(60), ["0.1"] * 60))
