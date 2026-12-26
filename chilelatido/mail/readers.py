"""Latido's reader list: sign-up with double opt-in, confirmation, preferences, unsubscribing and bounces.

This module runs as one AWS Lambda function behind a public function URL (aws/latido-mail.yaml) and keeps readers in
a DynamoDB table. It imports only the standard library and, when it runs for real, boto3, which the Lambda runtime
has. The deploy package is this file as readers.py, a two-line index.py and registry/mail_lists.csv
(scripts/package_mail_api.py). The sending step (chilelatido/mail/send.py) reads the same table through ``Store`` and
builds each reader's links with ``links``.

The site's pages under correo/ call it (chilelatido/site/mailpages.py, site/static/correo.js):

- POST /subscribe: email, lang and lists from the sign-up form, posted as an ordinary form (the answer is a redirect
  back to the site) or as JSON. A new address, or one that left, gets a confirmation email and nothing else until its
  owner opens the link. An address already on the list gets a link to its preferences instead. The answer is the
  same in every case, so the form never tells whether an address is subscribed.
- POST /confirm, /prefs, /save, /unsubscribe, /delete: JSON with the reader's link token ``t`` ("<id>.<secret>"), which
  only the emails sent to that address carry.
- POST /u/<t>?list=<key> (or all=1): the one-click unsubscribe of RFC 8058, which mail programs call from the
  List-Unsubscribe header. A GET there sends the browser to the site's unsubscribe page.
- SNS notifications of the configuration set's bounces and complaints: a permanent bounce or a complaint takes the
  address off every list.

Readers' addresses never go to the logs.
"""

from __future__ import annotations

import base64
import csv
import hmac
import html
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote

LANGS = ("es", "en")
SITE = "https://hridaykarnani.github.io/Latido/"
PENDING_DAYS = 7  # an unconfirmed sign-up is forgotten after a week (the table's time to live)
COOLDOWN = 10 * 60  # seconds between two emails the form sends the same address
PER_ADDRESS_DAILY = 3  # emails the form may send one address in a day
CONSENT = "2026-12"  # the version of the sign-up text a reader agreed to (chilelatido/site/mailpages.py)
STATUSES = ("pending", "active", "unsubscribed", "bounced", "complained")
TOKEN = re.compile(r"^([A-Za-z0-9_-]{16})\.([A-Za-z0-9_-]{32})$")
EMAIL = re.compile(r"^[^@\s<>()\[\]\\,;:\"']{1,64}@(?=.{4,253}$)([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}$")
ADDRESS = re.compile(r"[^\s<>\"']+@[^\s<>\"']+")
HERE = Path(__file__).resolve().parent


# ---------------------------------------------------------------- settings and lists


@dataclass
class Config:
    """The function's settings, from the environment the template gives it (aws/latido-mail.yaml)."""

    table: str = "latido-readers"
    sender: str = "Latido <datos@example.com>"
    reply_to: str = ""
    config_set: str = ""
    site: str = SITE
    tester: str = ""  # an address of Hriday's: marked as a tester when it confirms (the sending step's test mode)
    daily_cap: int = 300  # emails the form may send in a day, all addresses together

    @classmethod
    def from_env(cls) -> Config:
        env = os.environ
        site = env.get("SITE_URL") or SITE
        return cls(table=env.get("TABLE", cls.table), sender=env.get("FROM_ADDRESS", cls.sender),
                   reply_to=env.get("REPLY_TO", ""), config_set=env.get("CONFIG_SET", ""),
                   site=site if site.endswith("/") else site + "/", tester=normalize(env.get("TEST_ADDRESS")) or "",
                   daily_cap=int(env.get("DAILY_CAP") or cls.daily_cap))


def load_lists(path: str | Path | None = None, *, everything: bool = False) -> dict[str, dict]:
    """The emails readers can choose (registry/mail_lists.csv), the active ones unless ``everything``, in the file's
    order, keyed by their key."""
    candidates = [Path(path)] if path else [HERE / "mail_lists.csv", HERE.parents[1] / "registry" / "mail_lists.csv"]
    for candidate in candidates:
        if candidate.exists():
            with candidate.open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            return {r["key"]: r for r in rows if everything or r.get("status") == "active"}
    return {}


def normalize(value) -> str | None:
    """An email address as the list keeps it (trimmed and lowercased), or None when it is not one."""
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    return email if len(email) <= 254 and EMAIL.match(email) else None


def names(lists: dict[str, dict], keys, lang: str) -> str:
    """The lists' names joined as a sentence: "A y B", "A, B and C"."""
    items = [lists[k][f"name_{lang}"] for k in keys if k in lists]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + (" y " if lang == "es" else " and ") + items[-1]


# ---------------------------------------------------------------- links


def token_of(reader: dict) -> str:
    return f"{reader['id']}.{reader['token']}"


def page_url(site: str, page: str, lang: str, fragment: str = "", query: str = "") -> str:
    """An address on the site under correo/: the language in the query string, the reader's token after the #, which
    never reaches a server."""
    parts = [p for p in ("lang=en" if lang == "en" else "", query) if p]
    return f"{site}correo/{page + '/' if page else ''}" + ("?" + "&".join(parts) if parts else "") + \
        (f"#{fragment}" if fragment else "")


def links(site: str, api: str, reader: dict, list_key: str) -> dict[str, str]:
    """A reader's links in an email of ``list_key``: the footer's three and the List-Unsubscribe header's."""
    t, lang = token_of(reader), reader.get("lang") or "es"
    return {
        "unsubscribe_list_url": page_url(site, "baja", lang, f"t={t}&l={quote(list_key)}"),
        "unsubscribe_all_url": page_url(site, "baja", lang, f"t={t}&todo=1"),
        "manage_url": page_url(site, "preferencias", lang, f"t={t}"),
        "one_click": f"{api.rstrip('/')}/u/{t}?list={quote(list_key)}",
    }


# ---------------------------------------------------------------- storage


class Store:
    """The reader table in DynamoDB: one item per address (``id``, ``token``, ``email``, ``lang``, ``lists``,
    ``status``, dates), an index on ``email``, and one counter a day of the form's emails (``_meter#<day>``)."""

    def __init__(self, table_name: str, resource=None):
        import boto3

        self.table = (resource or boto3.resource("dynamodb")).Table(table_name)

    def get(self, rid: str) -> dict | None:
        return self.table.get_item(Key={"id": rid}).get("Item")

    def by_email(self, email: str) -> dict | None:
        from boto3.dynamodb.conditions import Key

        found = self.table.query(IndexName="email", KeyConditionExpression=Key("email").eq(email)).get("Items") or []
        return self.get(found[0]["id"]) if found else None

    def put(self, item: dict) -> None:
        self.table.put_item(Item=item)

    def update(self, rid: str, values: dict, remove: tuple = ()) -> None:
        names_, vals, sets = {}, {}, []
        for i, (key, value) in enumerate(values.items()):
            names_[f"#s{i}"], vals[f":s{i}"] = key, value
            sets.append(f"#s{i} = :s{i}")
        clauses = ["SET " + ", ".join(sets)] if sets else []
        if remove:
            for j, key in enumerate(remove):
                names_[f"#r{j}"] = key
            clauses.append("REMOVE " + ", ".join(f"#r{j}" for j in range(len(remove))))
        kwargs = {"Key": {"id": rid}, "UpdateExpression": " ".join(clauses), "ExpressionAttributeNames": names_}
        if vals:
            kwargs["ExpressionAttributeValues"] = vals
        self.table.update_item(**kwargs)

    def delete(self, rid: str) -> None:
        self.table.delete_item(Key={"id": rid})

    def count_today(self, day: str, cap: int, now: float) -> bool:
        """Count one more email from the form today, or False when the day's cap is reached."""
        from botocore.exceptions import ClientError

        try:
            self.table.update_item(Key={"id": f"_meter#{day}"}, UpdateExpression="ADD sent :one SET expires = :exp",
                                   ConditionExpression="attribute_not_exists(sent) OR sent < :cap",
                                   ExpressionAttributeValues={":one": 1, ":cap": cap, ":exp": int(now) + 3 * 86400})
            return True
        except ClientError as err:
            if err.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def active(self, list_key: str) -> list[dict]:
        """Every confirmed reader of ``list_key`` (for the sending step)."""
        from boto3.dynamodb.conditions import Attr

        items, kwargs = [], {"FilterExpression": Attr("status").eq("active") & Attr("lists").contains(list_key)}
        while True:
            page = self.table.scan(**kwargs)
            items += page.get("Items") or []
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def mark_sent(self, rid: str, list_key: str, issue: str) -> None:
        self.update(rid, {f"sent_{list_key}": issue})


class MemoryStore:
    """The same methods over a dict, for tests and local runs."""

    def __init__(self, items: list[dict] | None = None):
        self.items = {i["id"]: dict(i) for i in items or []}
        self.meters: dict[str, int] = {}

    def get(self, rid):
        item = self.items.get(rid)
        return dict(item) if item else None

    def by_email(self, email):
        return next((dict(i) for i in self.items.values() if i.get("email") == email), None)

    def put(self, item):
        self.items[item["id"]] = dict(item)

    def update(self, rid, values, remove=()):
        item = self.items[rid]
        item.update(values)
        for key in remove:
            item.pop(key, None)

    def delete(self, rid):
        self.items.pop(rid, None)

    def count_today(self, day, cap, now):
        if self.meters.get(day, 0) >= cap:
            return False
        self.meters[day] = self.meters.get(day, 0) + 1
        return True

    def active(self, list_key):
        return [dict(i) for i in self.items.values() if i.get("status") == "active" and list_key in (i.get("lists") or [])]

    def mark_sent(self, rid, list_key, issue):
        self.update(rid, {f"sent_{list_key}": issue})


# ---------------------------------------------------------------- the form's emails


TEXTS = {
    "confirm": {
        "es": {"subject": "Confirma tu suscripción a Latido",
               "intro": "Recibimos una solicitud para enviar {names} a este correo.",
               "action": "Para confirmarla, abre este enlace. Vence en 7 días.",
               "button": "Confirmar la suscripción",
               "ignore": "Si no la pediste, ignora este mensaje. No volveremos a escribirte."},
        "en": {"subject": "Confirm your Latido subscription",
               "intro": "We received a request to send {names} to this address.",
               "action": "To confirm it, open this link. It expires in 7 days.",
               "button": "Confirm the subscription",
               "ignore": "If you did not ask for it, ignore this message. We will not write again."},
    },
    "manage": {
        "es": {"subject": "Tu suscripción a Latido",
               "intro": "Este correo ya recibe {names}.",
               "action": "Para cambiar qué correos recibes o su idioma, abre este enlace.",
               "button": "Cambiar mis correos",
               "ignore": "Si no lo pediste, ignora este mensaje. Nada cambia."},
        "en": {"subject": "Your Latido subscription",
               "intro": "This address already gets {names}.",
               "action": "To change which emails you get or their language, open this link.",
               "button": "Change my emails",
               "ignore": "If you did not ask for this, ignore this message. Nothing changes."},
    },
    "signature": {"es": "Latido, Indicadores Económicos de Chile", "en": "Latido, Economic Indicators for Chile"},
}


def form_email(kind: str, lang: str, link: str, list_names: str, site: str) -> tuple[str, str, str]:
    """The subject, plain text and HTML of a confirmation ("confirm") or preferences ("manage") email."""
    t = TEXTS[kind][lang]
    intro = t["intro"].format(names=list_names)
    home = site + ("?lang=en" if lang == "en" else "")
    text = f"{intro}\n\n{t['action']}\n\n{link}\n\n{t['ignore']}\n\n{TEXTS['signature'][lang]}\n{home}\n"
    e = html.escape
    page = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"></head>'
            '<body style="margin:0;padding:24px 16px;background:#ffffff;">'
            '<div style="max-width:520px;margin:0 auto;font-family:Arial,Helvetica,sans-serif;color:#182033;">'
            '<p style="margin:0 0 20px 0;font-size:22px;font-weight:700;color:#17336f;">Latido</p>'
            f'<p style="margin:0 0 12px 0;font-size:16px;line-height:1.5;">{e(intro)}</p>'
            f'<p style="margin:0 0 20px 0;font-size:16px;line-height:1.5;">{e(t["action"])}</p>'
            f'<p style="margin:0 0 20px 0;"><a href="{e(link)}" style="display:inline-block;padding:11px 20px;'
            'background:#17336f;color:#ffffff;font-size:15px;font-weight:700;text-decoration:none;border-radius:4px;">'
            f'{e(t["button"])}</a></p>'
            f'<p style="margin:0 0 20px 0;font-size:13px;line-height:1.5;color:#586377;word-break:break-all;">{e(link)}</p>'
            f'<p style="margin:0 0 20px 0;font-size:14px;line-height:1.5;">{e(t["ignore"])}</p>'
            f'<p style="margin:0;font-size:13px;line-height:1.5;color:#586377;">{e(TEXTS["signature"][lang])}<br>'
            f'<a href="{e(home)}" style="color:#586377;">{e(site.removeprefix("https://").rstrip("/"))}</a></p>'
            '</div></body></html>')
    return t["subject"], text, page


class Mailer:
    """Sends the form's emails through SES (API v2)."""

    def __init__(self, config: Config, client=None):
        self.config = config
        self.client = client

    def send(self, to: str, subject: str, text: str, page: str) -> None:
        if self.client is None:
            import boto3

            self.client = boto3.client("sesv2")
        utf8 = lambda data: {"Data": data, "Charset": "UTF-8"}
        kwargs = {"FromEmailAddress": self.config.sender, "Destination": {"ToAddresses": [to]},
                  "Content": {"Simple": {"Subject": utf8(subject), "Body": {"Text": utf8(text), "Html": utf8(page)}}}}
        if self.config.reply_to:
            kwargs["ReplyToAddresses"] = [self.config.reply_to]
        if self.config.config_set:
            kwargs["ConfigurationSetName"] = self.config.config_set
        self.client.send_email(**kwargs)


# ---------------------------------------------------------------- requests


@dataclass
class Request:
    method: str
    path: str
    query: dict
    body: dict
    form: bool  # posted by an HTML form: answered with a redirect back to the site

    @classmethod
    def from_event(cls, event: dict) -> Request:
        http = (event.get("requestContext") or {}).get("http") or {}
        query = {k: v[-1] for k, v in parse_qs(event.get("rawQueryString") or "").items()}
        raw = event.get("body") or ""
        if event.get("isBase64Encoded") and raw:
            raw = base64.b64decode(raw).decode("utf-8", "replace")
        headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
        ctype = headers.get("content-type", "")
        form = "application/x-www-form-urlencoded" in ctype
        body: dict = {}
        if form:
            body = {k: (v if k == "lists" else v[-1]) for k, v in parse_qs(raw, keep_blank_values=True).items()}
        elif raw:
            try:
                parsed = json.loads(raw)
                body = parsed if isinstance(parsed, dict) else {}
            except ValueError:
                body = {}
        return cls((http.get("method") or "GET").upper(), event.get("rawPath") or "/", query, body, form)


def _json(status: int, data: dict) -> dict:
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(data)}


def _redirect(url: str) -> dict:
    return {"statusCode": 303, "headers": {"location": url, "cache-control": "no-store"}, "body": ""}


def _iso(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds")


def _day(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%d")


def _as_list(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def verified(store, t) -> dict | None:
    """The reader a link token belongs to, or None (a malformed token, an unknown id or a wrong secret)."""
    match = TOKEN.match(t) if isinstance(t, str) else None
    if not match:
        return None
    reader = store.get(match.group(1))
    if not reader or not hmac.compare_digest(str(reader.get("token", "")), match.group(2)):
        return None
    return reader


def may_email(reader: dict, now: float) -> bool:
    """Whether the form may email this address now: not within ``COOLDOWN`` of the last one, at most
    ``PER_ADDRESS_DAILY`` a day."""
    count = int(reader.get("emailed_count") or 0) if reader.get("emailed_day") == _day(now) else 0
    return now - float(reader.get("emailed_at") or 0) >= COOLDOWN and count < PER_ADDRESS_DAILY


def _stamp(reader: dict, now: float) -> dict:
    count = int(reader.get("emailed_count") or 0) if reader.get("emailed_day") == _day(now) else 0
    return {"emailed_at": int(now), "emailed_day": _day(now), "emailed_count": count + 1}


def new_reader(email: str, lang: str, chosen: list[str], now: float) -> dict:
    return {"id": secrets.token_urlsafe(12), "token": secrets.token_urlsafe(24), "email": email, "lang": lang,
            "lists": chosen, "status": "pending", "created": _iso(now), "updated": _iso(now), "consent": CONSENT,
            "expires": int(now) + PENDING_DAYS * 86400}


# ---------------------------------------------------------------- routes


def subscribe(req: Request, store, mailer, config: Config, lists: dict, now: float) -> dict:
    b = req.body
    lang = b.get("lang") if b.get("lang") in LANGS else "es"

    def answer(state: str) -> dict:  # revisa: check your inbox. invalido, elige, error: the form says what went wrong
        if req.form:
            return _redirect(page_url(config.site, "", lang, query=f"estado={state}"))
        return _json(200 if state == "revisa" else 400, {"ok": state == "revisa", "state": state})

    if str(b.get("sitio") or "").strip():  # the field people never see, which bots fill in
        return answer("revisa")
    email = normalize(b.get("email"))
    if not email:
        return answer("invalido")
    chosen = [k for k in dict.fromkeys(_as_list(b.get("lists"))) if k in lists]
    if not chosen:
        return answer("elige")
    reader = store.by_email(email)
    if reader and reader.get("status") == "active":
        if may_email(reader, now) and store.count_today(_day(now), config.daily_cap, now):
            mailer.send(email, *form_email("manage", reader.get("lang") or lang,
                                           page_url(config.site, "preferencias", reader.get("lang") or lang,
                                                    f"t={token_of(reader)}"),
                                           names(lists, reader.get("lists") or [], reader.get("lang") or lang),
                                           config.site))
            store.update(reader["id"], _stamp(reader, now))
        return answer("revisa")
    if reader is None:
        reader = new_reader(email, lang, chosen, now)
        store.put(reader)
    else:  # waiting for confirmation, or left before: ask again
        values = {"lang": lang, "lists": chosen, "status": "pending", "updated": _iso(now),
                  "expires": int(now) + PENDING_DAYS * 86400}
        store.update(reader["id"], values)
        reader = {**reader, **values}
    if may_email(reader, now) and store.count_today(_day(now), config.daily_cap, now):
        link = page_url(config.site, "confirmar", lang, f"t={token_of(reader)}")
        mailer.send(email, *form_email("confirm", lang, link, names(lists, chosen, lang), config.site))
        store.update(reader["id"], _stamp(reader, now))
    return answer("revisa")


def confirm(req: Request, store, config: Config, now: float) -> dict:
    reader = verified(store, req.body.get("t"))
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    status = reader.get("status")
    if status == "pending":
        values = {"status": "active", "confirmed": _iso(now), "updated": _iso(now)}
        if config.tester and reader.get("email") == config.tester:
            values["tester"] = True
        store.update(reader["id"], values, remove=("expires",))
        status = "active"
    if status != "active":  # an old confirmation link of someone who later left: they must sign up again
        return _json(400, {"ok": False, "error": "expired"})
    return _json(200, {"ok": True, "status": status, "lang": reader.get("lang") or "es",
                       "lists": list(reader.get("lists") or [])})


def prefs(req: Request, store) -> dict:
    reader = verified(store, req.body.get("t"))
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    active = reader.get("status") == "active"
    return _json(200, {"ok": True, "email": reader.get("email"), "lang": reader.get("lang") or "es",
                       "status": reader.get("status"), "lists": list(reader.get("lists") or []) if active else []})


def save(req: Request, store, lists: dict, now: float) -> dict:
    """New choices from the preferences page. Holding the link proves the address is the reader's, so choosing a list
    again subscribes it again."""
    reader = verified(store, req.body.get("t"))
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    lang = req.body.get("lang") if req.body.get("lang") in LANGS else reader.get("lang") or "es"
    chosen = [k for k in dict.fromkeys(_as_list(req.body.get("lists"))) if k in lists]
    status = "active" if chosen else "unsubscribed"
    store.update(reader["id"], {"lang": lang, "lists": chosen, "status": status, "updated": _iso(now)},
                 remove=("expires",))
    return _json(200, {"ok": True, "status": status, "lang": lang, "lists": chosen})


def _leave(store, reader: dict, key, everything: bool, now: float) -> dict:
    remaining = [] if everything else [k for k in (reader.get("lists") or []) if k != key]
    status = reader.get("status") if remaining else "unsubscribed"
    store.update(reader["id"], {"lists": remaining, "status": status, "updated": _iso(now)})
    return {"ok": True, "status": status, "lists": remaining}


def _truthy(value) -> bool:
    return str(value).lower() in ("1", "true", "yes", "si", "sí")


def unsubscribe(req: Request, store, now: float) -> dict:
    reader = verified(store, req.body.get("t"))
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    return _json(200, _leave(store, reader, req.body.get("list"), _truthy(req.body.get("all")), now))


def delete(req: Request, store) -> dict:
    reader = verified(store, req.body.get("t"))
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    store.delete(reader["id"])
    return _json(200, {"ok": True, "status": "deleted"})


def one_click(req: Request, store, config: Config, now: float) -> dict:
    """RFC 8058: a POST to the List-Unsubscribe address takes the reader off that list (or every list with all=1)
    without a page. A browser that opens the address gets the site's unsubscribe page, which asks first."""
    t = req.path[len("/u/"):]
    key, everything = req.query.get("list"), _truthy(req.query.get("all"))
    if req.method == "GET":
        match = TOKEN.match(t)
        lang = "es"
        fragment = (f"t={t}&" + ("todo=1" if everything else f"l={quote(key or '')}")) if match else ""
        return _redirect(page_url(config.site, "baja", lang, fragment))
    reader = verified(store, t)
    if reader is None:
        return _json(400, {"ok": False, "error": "invalid"})
    return _json(200, _leave(store, reader, key, everything, now))


def on_events(event: dict, store, now: float) -> dict:
    """Bounces and complaints from SES through SNS: a permanent bounce or a complaint takes the address off every
    list (SES also stops sending to it, through the account's suppression list)."""
    changed = 0
    for record in event.get("Records") or []:
        try:
            message = json.loads((record.get("Sns") or {}).get("Message") or "{}")
        except ValueError:
            continue
        kind = message.get("eventType") or message.get("notificationType")
        if kind == "Bounce" and (message.get("bounce") or {}).get("bounceType") == "Permanent":
            status, people = "bounced", (message["bounce"].get("bouncedRecipients") or [])
        elif kind == "Complaint":
            status, people = "complained", ((message.get("complaint") or {}).get("complainedRecipients") or [])
        else:
            continue
        for person in people:
            found = ADDRESS.search(str(person.get("emailAddress") or ""))
            email = normalize(found.group(0)) if found else None
            reader = store.by_email(email) if email else None
            if reader:
                store.update(reader["id"], {"status": status, "lists": [], "updated": _iso(now)})
                changed += 1
    print(f"events: {changed} readers taken off the lists")
    return {"ok": True, "changed": changed}


def route(req: Request, store, mailer, config: Config, lists: dict, now: float) -> dict:
    if req.path in ("/", "/health"):
        return _json(200, {"ok": True})
    if req.path.startswith("/u/"):
        return one_click(req, store, config, now)
    if req.method != "POST":
        return _json(405, {"ok": False, "error": "method"})
    if req.path == "/subscribe":
        return subscribe(req, store, mailer, config, lists, now)
    if req.path == "/confirm":
        return confirm(req, store, config, now)
    if req.path == "/prefs":
        return prefs(req, store)
    if req.path == "/save":
        return save(req, store, lists, now)
    if req.path == "/unsubscribe":
        return unsubscribe(req, store, now)
    if req.path == "/delete":
        return delete(req, store)
    return _json(404, {"ok": False, "error": "not_found"})


def handler(event, context=None, *, store=None, mailer=None, config: Config | None = None, lists: dict | None = None,
            now: float | None = None) -> dict:
    """The Lambda entry point (index.py in the deploy package calls it)."""
    config = config or Config.from_env()
    store = store if store is not None else Store(config.table)
    now = time.time() if now is None else now
    if isinstance(event, dict) and event.get("Records"):
        return on_events(event, store, now)
    lists = lists if lists is not None else load_lists(os.environ.get("LISTS_FILE"))
    req = Request.from_event(event if isinstance(event, dict) else {})
    try:
        return route(req, store, mailer if mailer is not None else Mailer(config), config, lists, now)
    except Exception as err:  # noqa: BLE001 - the reader gets a plain error, the log gets the kind and the route only
        print(f"error: {type(err).__name__} on {req.method} {req.path.split('/')[1] if '/' in req.path else ''}")
        if req.form:
            return _redirect(page_url(config.site, "", "es", query="estado=error"))
        return _json(500, {"ok": False, "error": "server"})
