"""Offline tests for the reader API (chilelatido/mail/readers.py): an in-memory table and a fake mailer stand in for
DynamoDB and SES. Every address here is made up (example.com, example.org)."""

import base64
import json
import re

import pytest

from chilelatido.mail import readers
from chilelatido.mail.readers import Config, MemoryStore, handler, links, load_lists, normalize

T0 = 1_798_000_000.0  # a fixed moment (2026-12-23, UTC)
LISTS = {"semana": {"key": "semana", "status": "active", "name_es": "Datos de la semana", "name_en": "This week's data",
                    "when_es": "Los sábados", "when_en": "Saturdays", "about_es": "x", "about_en": "y"},
         "cierre": {"key": "cierre", "status": "active", "name_es": "Cierre del día", "name_en": "The close",
                    "when_es": "x", "when_en": "y", "about_es": "x", "about_en": "y"}}
CONFIG = Config(table="t", sender="Latido <datos@latido.example.org>", reply_to="me@example.com", config_set="latido",
                site="https://hridaykarnani.github.io/Latido/", tester="tester@example.com", daily_cap=300)


class FakeMailer:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, page):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": page})


def event(path, body=None, method="POST", form=False, query=""):
    headers = {"content-type": "application/x-www-form-urlencoded" if form else "application/json"}
    if form:
        from urllib.parse import urlencode

        raw = urlencode(body or {}, doseq=True)
    else:
        raw = json.dumps(body or {})
    return {"rawPath": path, "rawQueryString": query, "headers": headers, "body": raw, "isBase64Encoded": False,
            "requestContext": {"http": {"method": method}}}


def call(store, mailer, ev, now=T0, config=CONFIG):
    return handler(ev, None, store=store, mailer=mailer, config=config, lists=LISTS, now=now)


def body(response):
    return json.loads(response["body"])


def token_in(text):
    return re.search(r"#t=([A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{32})", text).group(1)


def subscribed(store, mailer, email="ana@example.com", lang="es", lists=("semana",), now=T0):
    call(store, mailer, event("/subscribe", {"email": email, "lang": lang, "lists": list(lists)}), now=now)
    t = token_in(mailer.sent[-1]["text"])
    assert body(call(store, mailer, event("/confirm", {"t": t}), now=now + 60))["ok"]
    return t


def test_normalize_and_lists():
    assert normalize("  Ana.Perez+lat@Example.COM ") == "ana.perez+lat@example.com"
    for bad in ("", "ana", "ana@", "@example.com", "ana@example", "a b@example.com", "ana@exa mple.com", None, 3):
        assert normalize(bad) is None
    lists = load_lists()  # the repository's registry/mail_lists.csv
    assert list(lists) == ["semana"] and lists["semana"]["name_es"] == "Datos de la semana"
    assert readers.names(LISTS, ["semana", "cierre"], "es") == "Datos de la semana y Cierre del día"
    assert readers.names(LISTS, ["semana", "cierre"], "en") == "This week's data and The close"


def test_sign_up_by_form_sends_a_confirmation_and_redirects_back():
    store, mailer = MemoryStore(), FakeMailer()
    r = call(store, mailer, event("/subscribe", {"email": "Ana@Example.com", "lang": "es", "lists": ["semana"],
                                                 "sitio": ""}, form=True))
    assert r["statusCode"] == 303
    assert r["headers"]["location"] == "https://hridaykarnani.github.io/Latido/correo/?estado=revisa"
    (reader,) = store.items.values()
    assert reader["email"] == "ana@example.com" and reader["status"] == "pending" and reader["lists"] == ["semana"]
    assert reader["consent"] == readers.CONSENT and reader["expires"] == int(T0) + 7 * 86400
    (mail,) = mailer.sent
    assert mail["to"] == "ana@example.com" and mail["subject"] == "Confirma tu suscripción a Latido"
    assert "Datos de la semana" in mail["text"] and ";" not in mail["text"]
    assert f"https://hridaykarnani.github.io/Latido/correo/confirmar/#t={reader['id']}.{reader['token']}" in mail["text"]
    assert "Confirmar la suscripción" in mail["html"]
    # In English, the confirmation and the redirect are in English too.
    r = call(store, mailer, event("/subscribe", {"email": "bo@example.com", "lang": "en", "lists": "semana"}, form=True))
    assert r["headers"]["location"].endswith("/correo/?lang=en&estado=revisa")
    assert mailer.sent[-1]["subject"] == "Confirm your Latido subscription"
    assert "/correo/confirmar/?lang=en#t=" in mailer.sent[-1]["text"]


def test_sign_up_refuses_bad_input_and_ignores_bots():
    store, mailer = MemoryStore(), FakeMailer()
    assert body(call(store, mailer, event("/subscribe", {"email": "not an address", "lists": ["semana"]}))) == \
        {"ok": False, "state": "invalido"}
    assert body(call(store, mailer, event("/subscribe", {"email": "ana@example.com", "lists": ["nope"]}))) == \
        {"ok": False, "state": "elige"}
    r = call(store, mailer, event("/subscribe", {"email": "ana@example.com", "lists": ["semana"], "sitio": "x"}, form=True))
    assert r["headers"]["location"].endswith("estado=revisa")  # the same answer, nothing stored or sent
    assert not store.items and not mailer.sent


def test_confirm_activates_marks_the_tester_and_refuses_bad_tokens():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer, email="tester@example.com")
    (reader,) = store.items.values()
    assert reader["status"] == "active" and reader["tester"] is True and "expires" not in reader
    assert body(call(store, mailer, event("/confirm", {"t": t})))["ok"]  # twice is fine
    rid, secret = t.split(".")
    for bad in (f"{rid}.{'A' * 32}", "short.token", "", None, f"{'B' * 16}.{secret}"):
        assert body(call(store, mailer, event("/confirm", {"t": bad}))) == {"ok": False, "error": "invalid"}


def test_an_active_address_gets_its_preferences_link_and_the_same_answer():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer)
    answer = call(store, mailer, event("/subscribe", {"email": "ana@example.com", "lists": ["semana"]}), now=T0 + 3600)
    assert body(answer) == {"ok": True, "state": "revisa"}
    assert mailer.sent[-1]["subject"] == "Tu suscripción a Latido"
    assert f"/correo/preferencias/#t={t}" in mailer.sent[-1]["text"]
    assert next(iter(store.items.values()))["status"] == "active"


def test_the_form_cannot_flood_an_address_or_the_day():
    store, mailer = MemoryStore(), FakeMailer()
    ask = lambda email, now: call(store, mailer, event("/subscribe", {"email": email, "lists": ["semana"]}), now=now)
    ask("ana@example.com", T0)
    ask("ana@example.com", T0 + 60)  # within ten minutes: no second email
    assert len(mailer.sent) == 1
    ask("ana@example.com", T0 + 11 * 60)
    ask("ana@example.com", T0 + 22 * 60)
    ask("ana@example.com", T0 + 33 * 60)  # a fourth the same day: refused
    assert len(mailer.sent) == 3
    small = Config(**{**CONFIG.__dict__, "daily_cap": 1})
    store, mailer = MemoryStore(), FakeMailer()
    call(store, mailer, event("/subscribe", {"email": "a@example.com", "lists": ["semana"]}), config=small)
    call(store, mailer, event("/subscribe", {"email": "b@example.com", "lists": ["semana"]}), config=small)
    assert len(mailer.sent) == 1


def test_preferences_save_leave_and_come_back():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer, lists=("semana", "cierre"))
    got = body(call(store, mailer, event("/prefs", {"t": t})))
    assert got == {"ok": True, "email": "ana@example.com", "lang": "es", "status": "active", "lists": ["semana", "cierre"]}
    assert body(call(store, mailer, event("/save", {"t": t, "lists": ["cierre"], "lang": "en"}))) == \
        {"ok": True, "status": "active", "lang": "en", "lists": ["cierre"]}
    assert body(call(store, mailer, event("/save", {"t": t, "lists": []})))["status"] == "unsubscribed"
    assert body(call(store, mailer, event("/prefs", {"t": t})))["lists"] == []
    assert body(call(store, mailer, event("/save", {"t": t, "lists": ["semana"]})))["status"] == "active"


def test_unsubscribe_from_one_list_or_all_and_old_confirmations_expire():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer, lists=("semana", "cierre"))
    assert body(call(store, mailer, event("/unsubscribe", {"t": t, "list": "semana"}))) == \
        {"ok": True, "status": "active", "lists": ["cierre"]}
    assert body(call(store, mailer, event("/unsubscribe", {"t": t, "all": True}))) == \
        {"ok": True, "status": "unsubscribed", "lists": []}
    assert body(call(store, mailer, event("/confirm", {"t": t}))) == {"ok": False, "error": "expired"}


def test_one_click_unsubscribe_and_the_browser_redirect():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer)
    r = call(store, mailer, event(f"/u/{t}", method="GET", query="list=semana"))
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/correo/baja/#t={t}&l=semana")
    assert next(iter(store.items.values()))["status"] == "active"  # a GET changes nothing
    ev = event(f"/u/{t}", query="list=semana", form=True, body={"List-Unsubscribe": "One-Click"})
    assert body(call(store, mailer, ev)) == {"ok": True, "status": "unsubscribed", "lists": []}
    assert call(store, mailer, event("/u/nonsense", query="list=semana"))["statusCode"] == 400


def test_delete_erases_the_reader():
    store, mailer = MemoryStore(), FakeMailer()
    t = subscribed(store, mailer)
    assert body(call(store, mailer, event("/delete", {"t": t}))) == {"ok": True, "status": "deleted"}
    assert not store.items


def test_bounces_and_complaints_take_addresses_off_the_lists():
    store, mailer = MemoryStore(), FakeMailer()
    subscribed(store, mailer, email="ana@example.com")
    subscribed(store, mailer, email="bo@example.com", now=T0 + 7200)
    subscribed(store, mailer, email="cy@example.com", now=T0 + 9000)

    def sns(message):
        return {"Records": [{"EventSource": "aws:sns", "Sns": {"Message": json.dumps(message)}}]}

    bounce = {"eventType": "Bounce", "bounce": {"bounceType": "Permanent",
                                                "bouncedRecipients": [{"emailAddress": "Ana@Example.com"}]}}
    soft = {"eventType": "Bounce", "bounce": {"bounceType": "Transient",
                                              "bouncedRecipients": [{"emailAddress": "cy@example.com"}]}}
    complaint = {"notificationType": "Complaint",
                 "complaint": {"complainedRecipients": [{"emailAddress": "Bo <bo@example.com>"}]}}
    assert handler(sns(bounce), None, store=store, config=CONFIG, now=T0)["changed"] == 1
    assert handler(sns(soft), None, store=store, config=CONFIG, now=T0)["changed"] == 0
    assert handler(sns(complaint), None, store=store, config=CONFIG, now=T0)["changed"] == 1
    status = {r["email"]: (r["status"], r["lists"]) for r in store.items.values()}
    assert status == {"ana@example.com": ("bounced", []), "bo@example.com": ("complained", []),
                      "cy@example.com": ("active", ["semana"])}


def test_links_put_the_token_after_the_hash():
    reader = {"id": "A" * 16, "token": "b" * 32, "lang": "en"}
    got = links("https://hridaykarnani.github.io/Latido/", "https://abc.lambda-url.us-east-1.on.aws/", reader, "semana")
    t = f"{'A' * 16}.{'b' * 32}"
    assert got == {
        "unsubscribe_list_url": f"https://hridaykarnani.github.io/Latido/correo/baja/?lang=en#t={t}&l=semana",
        "unsubscribe_all_url": f"https://hridaykarnani.github.io/Latido/correo/baja/?lang=en#t={t}&todo=1",
        "manage_url": f"https://hridaykarnani.github.io/Latido/correo/preferencias/?lang=en#t={t}",
        "one_click": f"https://abc.lambda-url.us-east-1.on.aws/u/{t}?list=semana",
    }


def test_errors_answer_plainly_and_log_no_address(capsys):
    class Broken(MemoryStore):
        def by_email(self, email):
            raise RuntimeError(f"cannot reach the table for {email}")

    r = call(Broken(), FakeMailer(), event("/subscribe", {"email": "ana@example.com", "lists": ["semana"]}, form=True))
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("estado=error")
    out = capsys.readouterr().out
    assert "RuntimeError" in out and "example.com" not in out


def test_requests_read_base64_bodies_and_answer_health():
    raw = base64.b64encode(json.dumps({"t": "x"}).encode()).decode()
    ev = {"rawPath": "/prefs", "headers": {"Content-Type": "application/json"}, "body": raw, "isBase64Encoded": True,
          "requestContext": {"http": {"method": "POST"}}}
    assert body(call(MemoryStore(), FakeMailer(), ev)) == {"ok": False, "error": "invalid"}
    health = {"rawPath": "/health", "requestContext": {"http": {"method": "GET"}}}
    assert body(call(MemoryStore(), FakeMailer(), health)) == {"ok": True}
    assert call(MemoryStore(), FakeMailer(), event("/prefs", method="GET"))["statusCode"] == 405


@pytest.mark.parametrize("kind,lang", [("confirm", "es"), ("confirm", "en"), ("manage", "es"), ("manage", "en")])
def test_the_forms_emails_have_no_semicolons(kind, lang):
    from chilelatido.mail.render import visible_text

    subject, text, page = readers.form_email(kind, lang, "https://x.example.org/#t=1", "Datos de la semana",
                                             "https://hridaykarnani.github.io/Latido/")
    assert ";" not in subject + text + visible_text(page)
