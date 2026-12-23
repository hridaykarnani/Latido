"""Offline tests for the IPSA's daily closes: the Santiago exchange's bulletin (chilelatido.bolsa) and the closes file
(chilelatido.markets). Every bulletin here is synthetic: a hand-made PDF or text laid out like the exchange's, with
made-up numbers."""

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from chilelatido import site
from chilelatido.bolsa import Close, bulletin_url, change_gaps, parse_bulletin, parse_text
from chilelatido.markets import merge_closes, read_closes, read_meta, write_closes


def synthetic_pdf(lines: list[str]) -> bytes:
    """A one-page PDF with the given lines of text (Helvetica), built by hand."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = ("BT /F1 10 Tf 40 800 Td 12 TL " + " ".join(f"({esc(line)}) Tj T*" for line in lines) + " ET").encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def bulletin(day_text: str, ipsa_line: str) -> bytes:
    return synthetic_pdf([f"{day_text} (EMITIDO A LAS 18:23 HORAS.)", "RESUMEN DE MERCADO", "INDICES ACCIONARIOS",
                          "MSCI IGPA 53.229,23 0,12 0,42 -3,02 0,96", ipsa_line, "MSCI IPSA MAS TRANSADAS"])


def test_bulletin_address():
    assert bulletin_url(date(2026, 11, 23)).endswith("/Boletines%20Burstiles/ibd231126.pdf")


def test_parse_bulletin_reads_the_close_and_the_daily_change():
    data = bulletin("MARTES 22 DE DICIEMBRE DE 2026", "MSCI IPSA 10.514,02 0,12 0,42 -3,31 0,31")
    assert parse_bulletin(data, date(2026, 12, 22)) == Close(date(2026, 12, 22), 10514.02, 0.12)
    with pytest.raises(ValueError, match="dated"):
        parse_bulletin(data, date(2026, 12, 21))
    with pytest.raises(ValueError, match="not a PDF"):
        parse_bulletin(b"<html>File Not Found</html>")


def test_parse_text_reads_the_names_before_and_after_msci():
    before = parse_text("MIÉRCOLES 02 DE DICIEMBRE DE 2020 (EMITIDO A LAS 18:04 HORAS.)\n"
                        "AGUAS-A 230,000 4,07 SP IPSA 4.157,12 1,13 0,97 3,08 -10,98 SP IPSA ORO BLANCO 2,322 -2,60")
    assert before == Close(date(2020, 12, 2), 4157.12, 1.13)
    # The same close in two tables is one close; a falling day has a negative change.
    twice = parse_text("LUNES 23 DE NOVIEMBRE DE 2026\nMSCI IPSA 10.449,62 -0,96\nMSCI IPSA 10.449,62 -0,96 -0,96 1,91")
    assert twice.value == 10449.62 and twice.change == -0.96


def test_parse_text_refuses_what_it_cannot_trust():
    with pytest.raises(ValueError, match="several"):
        parse_text("LUNES 23 DE NOVIEMBRE DE 2026\nMSCI IPSA 10.449,62 0,96\nMSCI IPSA 10.500,00 1,00")
    with pytest.raises(ValueError, match="no IPSA"):
        parse_text("LUNES 23 DE NOVIEMBRE DE 2026\nMSCI IGPA 52.826,57 0,91")
    with pytest.raises(ValueError, match="no date"):
        parse_text("MSCI IPSA 10.449,62 0,96")
    with pytest.raises(ValueError, match="implausible"):
        parse_text("LUNES 23 DE NOVIEMBRE DE 2026\nMSCI IPSA 1,62 0,96")


def test_change_gaps_compare_only_consecutive_trading_days():
    days = pd.to_datetime(["2026-12-04", "2026-12-07", "2026-12-09", "2026-12-14"])
    closes = pd.Series([100.0, 101.0, 102.01, 110.0], index=days)
    changes = pd.Series([0.5, 1.0, 1.0, 5.0], index=days)
    # December 8 had no bulletin (a holiday), so the 9th is compared with the 7th; the 14th is not compared, since the
    # 10th and 11th have not been read.
    assert change_gaps(closes, changes, {date(2026, 12, 8)}) == {}
    changes[pd.Timestamp("2026-12-09")] = 2.0
    assert list(change_gaps(closes, changes, {date(2026, 12, 8)})) == [pd.Timestamp("2026-12-09")]


def test_merge_and_files_keep_the_reported_changes(tmp_path):
    old = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"]))
    new = pd.Series([3.5, 4.0], index=pd.to_datetime(["2026-12-03", "2026-12-04"]))
    merged = merge_closes(old, new)
    assert list(merged) == [1.0, 2.0, 3.5, 4.0]
    changes = pd.Series([0.1, 0.2], index=pd.to_datetime(["2026-12-03", "2026-12-04"]))
    write_closes(merged, tmp_path / "ipsa_daily.csv", {"source": "Bolsa de Santiago"}, changes)
    assert list(read_closes(tmp_path / "ipsa_daily.csv")) == [1.0, 2.0, 3.5, 4.0]
    assert list(read_closes(tmp_path / "ipsa_daily.csv", column="change")) == [0.1, 0.2]
    assert read_meta(tmp_path / "ipsa_daily.csv") == {"source": "Bolsa de Santiago"}


def build(tmp_path, source: str):
    days = pd.bdate_range("2025-01-02", "2026-12-21")
    closes = pd.Series([8000 + i for i in range(len(days))], index=days, dtype=float)
    write_closes(closes, tmp_path / "data" / "licensed" / "ipsa_daily.csv", {"source": source})
    site.build(tmp_path / "data" / "series", tmp_path / "out", now=datetime(2026, 12, 22, tzinfo=timezone.utc),
               calendar_path=tmp_path / "none.csv")
    home = (tmp_path / "out" / "index.html").read_text()
    return home.split('<div class="lang-version" lang="en" hidden>')[0], (tmp_path / "out" / "mercados" / "index.html").read_text()


def test_site_uses_the_exchange_closes(tmp_path):
    spanish, markets = build(tmp_path, "Bolsa de Santiago")
    assert '<span class="tile-source">Bolsa de Santiago</span>' in spanish and "21 dic" in spanish
    assert "cierre diario" in markets and "no se ofrecen para descarga" in markets
    assert "datos/chart-ipsa.csv" not in markets  # licensed closes are shown, not passed on


def test_site_ignores_closes_from_an_earlier_source(tmp_path):
    spanish, markets = build(tmp_path, "findic.cl")
    assert "findic" not in spanish and "findic" not in markets
    assert '<span class="tile-source">Bolsa de Santiago</span>' not in spanish


def test_reconcile_corrects_a_provisional_close_from_the_next_days_change():
    from chilelatido.bolsa import reconcile

    # Synthetic, after September 2026: the 14th printed 11,272.10, but the 15th's change (−0,17%) is against 11,342.
    days = pd.to_datetime(["2026-09-11", "2026-09-14", "2026-09-15", "2026-09-16"])
    closes = pd.Series([11220.60, 11272.10, 11322.60, 11235.60], index=days)
    changes = pd.Series([0.20, 0.46, -0.17, -0.77], index=days)
    fixed, corrected = reconcile(closes, changes)
    assert list(corrected) == [pd.Timestamp("2026-09-14")]
    assert corrected[pd.Timestamp("2026-09-14")] == (11272.10, 11341.88)
    assert fixed[pd.Timestamp("2026-09-14")] == 11341.88 and fixed[pd.Timestamp("2026-09-15")] == 11322.60
    # A gap (a holiday or a day without a bulletin) is left alone.
    gap = closes.drop(pd.Timestamp("2026-09-14"))
    assert reconcile(gap, changes)[1] == {}
