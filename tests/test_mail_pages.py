"""Offline tests for the email pages under correo/ (chilelatido/site/mailpages.py): what is built before and after
the reader API exists, and before and after sign-up opens. The settings, the issue and its subject are made up."""

import json
from datetime import UTC, datetime

import pytest

from chilelatido import site
from chilelatido.mail import archive, send

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
API = "https://abc123.lambda-url.us-east-1.on.aws/"


def settings_file(tmp_path, monkeypatch, **switches):
    path = tmp_path / "mail.json"
    data = {"region": "us-east-1", "api": API, "role": "arn:aws:iam::123456789012:role/latido-github",
            "domain": "latido.example.org", "from": "Latido <datos@latido.example.org>", "reply_to": "me@example.com"}
    path.write_text(json.dumps(data | switches), encoding="utf-8")
    monkeypatch.setattr(send, "SETTINGS", path)


def build(tmp_path, monkeypatch, emails=None):
    monkeypatch.setattr(archive, "EMAILS", emails or tmp_path / "no-emails")
    out = tmp_path / "out"
    site.build(tmp_path / "series", out, now=NOW, calendar_path=tmp_path / "none.csv")
    return out


def test_before_the_api_exists_only_the_archive_page_is_built(tmp_path, monkeypatch):
    monkeypatch.setattr(send, "SETTINGS", tmp_path / "missing.json")
    out = build(tmp_path, monkeypatch)
    page = (out / "correo" / "index.html").read_text()
    assert "Pronto podrás recibir Datos de la semana" in page and "Soon you will be able to get" in page
    assert 'class="contact-form mail-form"' not in page and '<meta name="robots" content="noindex">' in page
    assert not (out / "correo" / "confirmar").exists() and not (out / "correo" / "baja").exists()
    assert "correo/" not in (out / "sitemap.xml").read_text()
    assert "suscríbete" not in (out / "index.html").read_text()


def test_with_the_api_the_form_waits_for_testers_until_sign_up_opens(tmp_path, monkeypatch):
    settings_file(tmp_path, monkeypatch, signup=False)
    out = build(tmp_path, monkeypatch)
    page = (out / "correo" / "index.html").read_text()
    assert f'action="{API}subscribe"' in page and "hidden data-test" in page
    assert page.count('name="sitio"') == 2 and page.count('name="lists" value="semana" checked') == 2
    for slug in ("confirmar", "preferencias", "baja"):
        token_page = (out / "correo" / slug / "index.html").read_text()
        assert '<meta name="robots" content="noindex">' in token_page and f'data-api="{API}"' in token_page
        assert "Correo (chilelatido/site/mailpages.py" in token_page  # correo.js, on these pages only
        assert 'raw.split("&")' in token_page  # inlined as code, not escaped as text
        assert 'url("../../fonts/archivo-latin.woff2")' in token_page and 'href="../../actividad/"' in token_page
    assert "Correo (chilelatido/site/mailpages.py" not in (out / "index.html").read_text()
    sitemap = (out / "sitemap.xml").read_text()
    assert "correo" not in sitemap
    unsub = (out / "correo" / "baja" / "index.html").read_text()
    assert "¿Dejar de recibir Datos de la semana?" in unsub and "Stop getting This week&#39;s data?" in unsub


def test_once_sign_up_opens_the_page_is_public_and_the_footer_invites(tmp_path, monkeypatch):
    settings_file(tmp_path, monkeypatch, signup=True)
    out = build(tmp_path, monkeypatch)
    page = (out / "correo" / "index.html").read_text()
    assert "hidden data-test" not in page and "noindex" not in page
    assert "Datos de la semana llega los sábados" in page and "Qué datos guardamos" in page
    assert "https://hridaykarnani.github.io/Latido/correo/" in (out / "sitemap.xml").read_text()
    home = (out / "index.html").read_text()
    assert '<a href="correo/">suscríbete</a>' in home and '<a href="correo/?lang=en">subscribe</a>' in home
    assert '<a href="../correo/">suscríbete</a>' in (out / "inflacion" / "index.html").read_text()


def test_the_archive_lists_kept_issues_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(send, "SETTINGS", tmp_path / "missing.json")
    emails = tmp_path / "emails"
    for day, subject in (("2026-12-19", "Datos de la semana: PIB"), ("2026-12-26", "Datos de la semana: IPC")):
        folder = emails / "semana" / day
        (folder / "en").mkdir(parents=True)
        (folder / "index.html").write_text("<p>es</p>")
        (folder / "en" / "index.html").write_text("<p>en</p>")
        (folder / "meta.json").write_text(json.dumps({"subject": {"es": subject, "en": subject.replace("Datos de la semana", "This week's data")}}))
    out = build(tmp_path, monkeypatch, emails=emails)
    page = (out / "correo" / "index.html").read_text()
    newer, older = page.index('href="semana/2026-12-26/"'), page.index('href="semana/2026-12-19/"')
    assert newer < older and "sábado 26 de diciembre de 2026" in page and "Datos de la semana: IPC" in page
    assert 'href="semana/2026-12-26/en/"' in page and "This week&#39;s data: CPI" not in page  # subjects as kept
    assert (out / "correo" / "semana" / "2026-12-26" / "en" / "index.html").exists()


def test_the_email_pages_have_no_semicolons(tmp_path, monkeypatch):
    from test_site import ReaderText

    settings_file(tmp_path, monkeypatch, signup=True)
    out = build(tmp_path, monkeypatch)
    found = []
    for page in sorted((out / "correo").rglob("index.html")):
        found += [t for t in ReaderText(page.read_text()).texts if ";" in t]
    assert not found, found[:5]


@pytest.mark.parametrize("slug", ["confirmar", "preferencias", "baja"])
def test_token_pages_link_back_in_the_readers_language(tmp_path, monkeypatch, slug):
    settings_file(tmp_path, monkeypatch, signup=True)
    out = build(tmp_path, monkeypatch)
    page = (out / "correo" / slug / "index.html").read_text()
    assert 'href="../../correo/"' in page or slug == "baja"
    if slug != "preferencias":
        assert 'href="../preferencias/?lang=en"' in page and 'href="../preferencias/"' in page
