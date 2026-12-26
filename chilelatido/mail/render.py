"""The weekly email as HTML for mail programs and as plain text (site/templates/mail).

The links to unsubscribe and to manage a subscription stay as placeholders ({{unsubscribe_list_url}} and so on) that
the sending step fills for each reader. The web copy, which no reader is subscribed through, gets the site's address
in their place (``web_copy``).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from jinja2 import Environment, FileSystemLoader, select_autoescape

from chilelatido.mail import weekly
from chilelatido.site.pages import SITE_DIR

TEMPLATES = SITE_DIR / "templates" / "mail"


@dataclass
class Rendered:
    subject: str
    preheader: str
    html: str
    text: str


def _env(autoescape: bool) -> Environment:
    return Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]) if autoescape else False,
                       trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True)


def links(w: weekly.Weekly, web_copy: bool = False) -> dict[str, str]:
    """The addresses for the footer: placeholders for the sending step, or the site's for the web copy."""
    if web_copy:
        site = w.site_url
        return {"unsubscribe_list": site, "unsubscribe_all": site, "manage": site, "subscribe": weekly.SUBSCRIBE}
    return {"unsubscribe_list": weekly.UNSUBSCRIBE_LIST, "unsubscribe_all": weekly.UNSUBSCRIBE_ALL,
            "manage": weekly.MANAGE, "subscribe": weekly.SUBSCRIBE}


def render(w: weekly.Weekly, web_copy: bool = False) -> Rendered:
    values = links(w, web_copy)
    page = _env(True).get_template("weekly.html.j2").render(w=w, **values)
    text = _env(False).get_template("weekly.txt.j2").render(w=w, **values)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return Rendered(w.subject, w.preheader, page, text)


def visible_text(page: str) -> str:
    """The words a reader sees in an HTML email: tags, styles and the head left out."""
    body = re.sub(r"(?is)<(head|style|script)\b.*?</\1>", " ", page)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(body)).strip()
