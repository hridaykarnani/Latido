"""The search box's index: every page, section, panel, chart, table row and headline tile on the site, in both
languages, with the anchor it lives at. It is built once per site build and embedded in every page, so the search
works without a server, offline and in the preview.

Each entry is a list: [kind, page slug, anchor, title in Spanish, title in English, where in Spanish, where in
English, extra words in Spanish, extra words in English]. Kinds: "g" page, "s" section, "p" panel, "c" chart,
"r" table row or small table, "t" headline tile. Chart anchors are "<lang>-<anchor>" (the figures' ids); every other
anchor is plain in Spanish and starts with "en-" in English, as everywhere on the site. A chart that comes as a
levels/changes switch gives one entry per view; the page shows the view a link points to.
"""

from __future__ import annotations

import json

from markupsafe import Markup

SEP = " › "


def _text(value) -> str:
    return " ".join(str(value or "").split())


def _chart_entries(slug: str, es, en, where: tuple[str, str]) -> list[list[str]]:
    """One entry per chart; a levels/changes switch gives one per view, so a search for the change opens that view."""
    out = []
    for c_es, c_en in zip(es, en):
        if getattr(c_es, "is_picker", False) or getattr(c_es, "is_tool", False):
            continue
        if c_es.is_switch:
            views = zip(c_es.views, c_en.views, c_es.view_labels, c_en.view_labels)
        else:
            views = [(c_es, c_en, "", "")]
        for v_es, v_en, label_es, label_en in views:
            anchor = v_es.id.split("-", 1)[1]  # "es-chart-x" -> "chart-x"
            out.append(["c", slug, anchor, _text(v_es.title), _text(v_en.title), where[0], where[1], label_es, label_en])
    return out


def _panel_entries(slug: str, panels_es, panels_en, anchor_for, where: tuple[str, str]) -> list[list[str]]:
    out = []
    for i, (p_es, p_en) in enumerate(zip(panels_es, panels_en), start=1):
        out.append(["p", slug, anchor_for(i), _text(p_es.title), _text(p_en.title), where[0], where[1], "", ""])
        inner = (where[0] + SEP + _text(p_es.title), where[1] + SEP + _text(p_en.title))
        out += _chart_entries(slug, p_es.charts, p_en.charts, inner)
    return out


def _rows(slug: str, anchor: str, tables_es, tables_en, where: tuple[str, str]) -> list[list[str]]:
    out = []
    for t_es, t_en in zip(tables_es, tables_en):
        for r_es, r_en in zip(t_es.rows, t_en.rows):
            out.append(["r", slug, anchor, _text(r_es.label), _text(r_en.label), where[0] + SEP + _text(t_es.title),
                        where[1] + SEP + _text(t_en.title), _text(r_es.note), _text(r_en.note)])
    return out


def home_entries(home_es, home_en, names: tuple[str, str]) -> list[list[str]]:
    """The front page: its tiles, the four questions (panels q-1 to q-4) and the latest-readings tables."""
    out = [["g", "", "", names[0], names[1], "", "", "", ""]]
    for t_es, t_en in zip(home_es.tiles, home_en.tiles):
        out.append(["t", "", "h-tiles", _text(t_es.label), _text(t_en.label), names[0], names[1],
                    _text(t_es.detail), _text(t_en.detail)])
    out += _panel_entries("", home_es.questions, home_en.questions, lambda i: f"q-{i}", names)
    out += _panel_entries("", getattr(home_es, "compass", []), getattr(home_en, "compass", []), lambda i: f"pulso-{i}", names)
    out += _rows("", "h-t", home_es.tables, home_en.tables, names)
    return out


def page_entries(slug: str, page_es, page_en) -> list[list[str]]:
    """A section page: the page, its sections, panels (anchored "<section>-<n>"), charts, small tables and rows."""
    names = (_text(page_es.title), _text(page_en.title))
    out = [["g", slug, "", names[0], names[1], "", "", _text(page_es.intro), _text(page_en.intro)]]
    for s_es, s_en in zip(page_es.sections, page_en.sections):
        where = (names[0] + SEP + _text(s_es.title), names[1] + SEP + _text(s_en.title))
        out.append(["s", slug, s_es.id, _text(s_es.title), _text(s_en.title), names[0], names[1],
                    _text(s_es.intro), _text(s_en.intro)])
        out += _panel_entries(slug, s_es.panels, s_en.panels, lambda i, sid=s_es.id: f"{sid}-{i}", where)
        for small_es, small_en in list(zip(s_es.grids, s_en.grids)) + list(zip(s_es.bars, s_en.bars)):
            out.append(["r", slug, s_es.id, _text(small_es.title), _text(small_en.title), where[0], where[1], "", ""])
        out += _rows(slug, s_es.id, s_es.tables, s_en.tables, where)
    return out


def methods_entries(slug: str, methods_es, methods_en) -> list[list[str]]:
    names = (_text(methods_es.title), _text(methods_en.title))
    out = [["g", slug, "", names[0], names[1], "", "", "", ""]]
    for t_es, t_en in zip(methods_es.topics, methods_en.topics):
        out.append(["s", slug, t_es.id, _text(t_es.title), _text(t_en.title), names[0], names[1], "", ""])
    return out


def index_json(entries: list[list[str]]) -> Markup:
    """The index as JSON that is safe inside <script type="application/json">."""
    text = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    return Markup(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
