"""Offline tests for the search index (chilelatido/site/search.py) and its place in the pages. Every series is synthetic."""

import json
import re
from datetime import datetime, timezone

import pandas as pd

from chilelatido import site
from chilelatido.tidy import write_series

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
PAGES = ["", "actividad", "empleo", "inflacion", "mercados", "comercio", "fiscal", "internacional", "calendario", "metodos",
         "acerca"]


def build(tmp_path):
    root = tmp_path / "series"
    months = pd.date_range("2017-01-01", "2026-10-01", freq="MS")
    for key in ("imacec_nonmining_sa", "imacec_sa", "imacec_mining_sa", "imacec_nonmining", "imacec", "iali"):
        write_series(key, pd.Series([100.0 + i * 0.2 for i in range(len(months))], index=months), root)
    write_series("cpi_yoy", pd.Series(4.0, index=months), root)
    site.build(root, tmp_path / "out", now=NOW, calendar_path=tmp_path / "none.csv")
    return tmp_path / "out"


def index_of(html: str) -> list:
    match = re.search(r'<script type="application/json" id="search-index">(.*?)</script>', html, re.S)
    assert match, "every page embeds the search index"
    return json.loads(match.group(1))


def ids_in(html: str) -> set:
    return set(re.findall(r'\sid="([^"]+)"', html))


def test_every_page_carries_the_same_index(tmp_path):
    out = build(tmp_path)
    pages = {slug: (out / slug / "index.html" if slug else out / "index.html").read_text() for slug in PAGES}
    indexes = {slug: index_of(html) for slug, html in pages.items()}
    first = indexes[""]
    assert all(index == first for index in indexes.values())
    assert {e[1] for e in first if e[0] == "g"} >= set(PAGES)
    for html in pages.values():  # the box starts hidden: it needs the script to work
        assert '<div class="site-search" role="search" data-lang="es"' in html and 'data-lang="en"' in html


def test_every_anchor_in_the_index_exists_in_both_languages(tmp_path):
    out = build(tmp_path)
    entries = index_of((out / "index.html").read_text())
    ids = {slug: ids_in((out / slug / "index.html" if slug else out / "index.html").read_text()) for slug in PAGES}
    missing = []
    for kind, slug, anchor, *_ in entries:
        if not anchor:
            continue
        for lang in ("es", "en"):
            target = f"{lang}-{anchor}" if kind == "c" else (f"en-{anchor}" if lang == "en" else anchor)
            if target not in ids[slug]:
                missing.append((slug, target))
    assert not missing, missing[:10]


def test_both_views_of_a_switch_are_searchable(tmp_path):
    out = build(tmp_path)
    entries = index_of((out / "index.html").read_text())
    charts = {(slug, anchor): (es, en, extra_es) for kind, slug, anchor, es, en, _, _, extra_es, _ in entries if kind == "c"}
    assert charts[("actividad", "chart-imacec-levels")][0] == "Imacec desestacionalizado, índice 2018 = 100"
    changes = charts[("actividad", "chart-imacec-changes")]
    assert changes[1].startswith("IMACEC, 12-month change") and changes[2] == "Variación en 12 meses"


def test_index_json_cannot_close_its_script_tag():
    from chilelatido.site.search import index_json

    text = str(index_json([["c", "x", "y", "</script><b>", "a & b", "", "", "", ""]]))
    assert "</script>" not in text and "<b>" not in text and "&" not in text
    assert json.loads(text)[0][3] == "</script><b>"
