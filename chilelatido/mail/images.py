"""The email's charts as PNG files, drawn by the site's own export (site/static/charts.js, ``latidoChartImage``): the
chart as the page shows it, with its title, caption, legend and the site's name and address, at twice the size.

The built site (scripts/build_site.py) is served from a local address and opened in headless Chrome or Chromium through
Playwright, which the mail workflow installs. GitHub's runners come with Google Chrome, so no browser is downloaded.
"""

from __future__ import annotations

import base64
import functools
import http.server
import threading
from contextlib import contextmanager
from pathlib import Path

from chilelatido.site.fmt import SITE

WIDTH = 720  # the browser's width: the site's one-column layout, so a chart is about as wide as the email


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # no request log in the build output
        pass


@contextmanager
def serve(root: Path):
    """The built site at a local address, for the browser."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()


QUIET = ["--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-first-run",
         "--disable-default-apps"]  # the browser only reads the local site


def _launch(playwright):
    try:
        return playwright.chromium.launch(channel="chrome", args=QUIET)
    except Exception:  # noqa: BLE001 - no Chrome installed: Playwright's own Chromium, if it was downloaded
        return playwright.chromium.launch(args=QUIET)


def draw(site_dir: str | Path, charts: list[tuple[str, str, str]], out_dir: str | Path, timeout_ms: int = 20000
         ) -> dict[tuple[str, str], Path]:
    """Draw each (language, page, chart id) of ``charts`` from the built site in ``site_dir`` into ``out_dir`` as
    <chart id>-<language>.png. Returns {(language, chart id): path} for the charts drawn; a chart the page lacks is
    left out."""
    from playwright.sync_api import sync_playwright

    site_dir, out_dir = Path(site_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    drawn: dict[tuple[str, str], Path] = {}
    with serve(site_dir) as base, sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(viewport={"width": WIDTH, "height": 1000}, device_scale_factor=1)
        for lang, slug, cid in charts:
            url = base + (f"{slug}/" if slug else "") + ("?lang=en" if lang == "en" else "")
            page.goto(url, wait_until="load")
            page.wait_for_function("typeof window.latidoChartImage === 'function'", timeout=timeout_ms)
            target = f"{lang}-{cid}"
            if not page.locator(f"#{target}").count():
                continue  # the chart is not on the page (its data are missing): no image
            page.wait_for_selector(f"#{target} svg", state="attached", timeout=timeout_ms)
            page.evaluate("id => document.getElementById(id).scrollIntoView()", target)
            address = (SITE + (f"{slug}/" if slug else "")).split("://", 1)[1]
            data = page.evaluate("([id, where]) => window.latidoChartImage(id, where)", [target, address])
            if not data or "," not in data:
                continue
            path = out_dir / f"{cid}-{lang}.png"
            path.write_bytes(base64.b64decode(data.split(",", 1)[1]))
            drawn[(lang, cid)] = path
        browser.close()
    return drawn
