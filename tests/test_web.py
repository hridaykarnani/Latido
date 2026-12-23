"""Offline tests for chilelatido.web. The HTML and the zip are synthetic, built in the tests."""

import io
import zipfile

import pytest

from chilelatido.vintage import VintageStore
from chilelatido.web import Fetched, archive_key, check_url, fetch, summarize


def test_only_official_https_hosts_are_allowed():
    assert check_url("https://www.bcentral.cl/web/banco-central/calendario-estadistico")
    for bad in ("http://www.bcentral.cl/", "https://example.com/x", "https://bcentral.cl.evil.com/"):
        with pytest.raises(ValueError):
            check_url(bad)


def test_archive_key_is_a_safe_name():
    key = archive_key("https://www.ine.gob.cl/docs/ipc base.zip?sfvrsn=4")
    assert key == "www.ine.gob.cl_docs_ipc_base.zip_sfvrsn_4"


class FakeResponse:
    def __init__(self, content):
        self.status_code, self.content, self.url = 200, content, "https://www.bcentral.cl/x"
        self.headers = {"Content-Type": "text/html; charset=utf-8"}


class FakeSession:
    def get(self, url, timeout, headers):
        assert "ChileLatido" in headers["User-Agent"]
        return FakeResponse(b"<html><title>Synthetic</title><body><p>Enero</p></body></html>")


def test_fetch_archives_raw_bytes(tmp_path):
    store = VintageStore(tmp_path)
    fetched = fetch("https://www.bcentral.cl/x", store, FakeSession())
    saved = list((tmp_path / "web").rglob("*.raw.gz"))
    assert fetched.status == 200 and len(saved) == 1
    assert list((tmp_path / "web").rglob("*.meta.json"))


def test_html_summary_finds_text_and_links():
    html = """<html><head><title>Calendario sintético</title></head><body>
      <select name="anio"><option value="2026">2026</option><option value="2027">2027</option></select>
      <div class="month"><h3>Enero</h3><ul><li><span class="day">2</span> <a href="/imacec">IMACEC - noviembre</a></li></ul></div>
      <a href="/files/agenda.xlsx">Agenda</a></body></html>"""
    text = summarize(Fetched("https://www.bcentral.cl/c", 200, "text/html", html.encode()), find=["Enero"])
    assert "title: Calendario sintético" in text
    assert "select name=anio" in text and "2027=2027" in text
    assert "/files/agenda.xlsx" in text
    assert "find 'Enero': path h3 < div.month" in text
    assert "IMACEC - noviembre" in text


def test_zip_summary_lists_members_and_first_lines():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("base.csv", "a;b\n1;2\n")
    text = summarize(Fetched("https://www.ine.gob.cl/z.zip", 200, "application/zip", buffer.getvalue()))
    assert "member base.csv" in text and "| a;b" in text


def test_grep_shows_script_context():
    html = '<html><body><div data-folder="abc"></div><script>load("/api/docs?folder=" + id)</script></body></html>'
    text = summarize(Fetched("https://www.ine.gob.cl/x", 200, "text/html", html.encode()), grep=[r"/api/\w+"])
    assert "grep '/api/\\\\w+': 1 match(es)" in text
    assert 'load("/api/docs?folder="' in text
