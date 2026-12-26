"""Send an issue of a Latido email to its readers through Amazon SES (aws/latido-mail.yaml).

``send_issue`` reads an issue folder (chilelatido/mail/archive.py: mail-es.html, mail-es.txt, mail-en.html,
mail-en.txt and meta.json), puts each reader's links where the placeholders are (chilelatido/mail/readers.links),
builds the message with the List-Unsubscribe headers of RFC 2369 and RFC 8058, and sends it as raw MIME at the rate
the account allows. Modes:

- ``dry`` sends nothing and counts who would get it;
- ``test`` sends only to readers marked as testers (Hriday's address, which works while SES is in its sandbox);
- ``all`` sends to every confirmed reader of the list, only when registry/mail.json says ``sending``, the issue's
  checks passed, it is not older than ``MAX_AGE_DAYS`` and it has not gone out before.

A reader who already got the issue (``sent_<list>`` in the table) is skipped, so a run that stops halfway can start
again. Addresses never reach the logs: GitHub's public log shows counts only.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, fields
from datetime import date
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid
from html import escape
from pathlib import Path

from chilelatido.mail.readers import links, load_lists

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "registry" / "mail.json"
PLACEHOLDERS = ("unsubscribe_list_url", "unsubscribe_all_url", "manage_url")
MAX_AGE_DAYS = 3  # an issue goes out on its Saturday, or by Tuesday at the latest
THROTTLED = {"TooManyRequestsException", "Throttling", "ThrottlingException"}
STOP = {"SendingPausedException", "AccountSuspendedException", "MailFromDomainNotVerifiedException",
        "LimitExceededException", "AccessDeniedException", "ExpiredTokenException"}


@dataclass
class Settings:
    """registry/mail.json: where the AWS side is (the template's ForClaude output) and two switches Hriday turns on."""

    region: str = "us-east-1"
    api: str = ""  # the reader API, the function URL with its final slash
    role: str = ""  # the role GitHub's workflows assume
    domain: str = ""  # the sending domain
    sender: str = ""  # "Latido <datos@...>" (key "from" in the file)
    reply_to: str = ""
    table: str = "latido-readers"
    function: str = "latido-readers"
    configuration_set: str = "latido"
    signup: bool = False  # the sign-up form is open to everyone (after AWS grants production access)
    sending: bool = False  # the sending step may send to every reader

    @property
    def ready(self) -> bool:
        return bool(self.api and self.role and self.sender and self.domain)


def load_settings(path: str | Path | None = None) -> Settings:
    path = Path(path) if path else SETTINGS
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if "from" in data:
        data["sender"] = data.pop("from")
    known = {f.name for f in fields(Settings)}
    settings = Settings(**{k: v for k, v in data.items() if k in known})
    if settings.api and not settings.api.endswith("/"):
        settings.api += "/"
    return settings


class SendRefused(Exception):
    """The issue may not go out (the reason is the message)."""


@dataclass
class Result:
    mode: str
    list_key: str
    issue: str
    readers: int = 0
    sent: int = 0
    skipped: int = 0  # already had this issue
    failed: dict = field(default_factory=dict)  # error code -> count
    by_lang: dict = field(default_factory=dict)
    stopped: str = ""  # the error that stopped the run, if one did

    def summary(self) -> dict:
        return {"mode": self.mode, "list": self.list_key, "issue": self.issue, "readers": self.readers, "sent": self.sent,
                "skipped": self.skipped, "failed": self.failed, "by_lang": self.by_lang, "stopped": self.stopped}


def personalize(body: str, values: dict[str, str], html_body: bool) -> str:
    """The email with one reader's links in place of the placeholders (escaped for HTML: an & in an address)."""
    for key in PLACEHOLDERS:
        url = values[key]
        body = body.replace("{{" + key + "}}", escape(url, quote=True) if html_body else url)
    return body


def message(meta: dict, lang: str, html_body: str, text_body: str, to: str, values: dict, settings: Settings,
            list_key: str, list_name: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = settings.sender
    msg["To"] = to
    if settings.reply_to:
        msg["Reply-To"] = settings.reply_to
    msg["Subject"] = meta["subject"][lang]
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain=settings.domain or None)
    msg["List-Id"] = f"{list_name} <{list_key}.{settings.domain}>"
    msg["List-Unsubscribe"] = f"<{values['one_click']}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(personalize(text_body, values, False))
    msg.add_alternative(personalize(html_body, values, True), subtype="html")
    return msg


def _code(err: Exception) -> str:
    response = getattr(err, "response", None) or {}
    return str((response.get("Error") or {}).get("Code") or type(err).__name__)


def check(meta: dict, mode: str, settings: Settings, today: date, force: bool) -> None:
    """Refuse an issue that may not go out in this mode."""
    if not settings.ready:
        raise SendRefused("registry/mail.json has no API, role, sender or domain yet: deploy aws/latido-mail.yaml first.")
    if any(meta.get("checks", {}).values()):
        raise SendRefused(f"The issue's checks failed: {meta['checks']}")
    if mode != "all" or force:
        return
    if not settings.sending:
        raise SendRefused("Sending to every reader is off (registry/mail.json, sending).")
    if meta.get("sent"):
        raise SendRefused(f"This issue already went out ({meta['sent'].get('at', '')}). Use --force to send it again.")
    if (today - date.fromisoformat(meta["issue"])).days > MAX_AGE_DAYS:
        raise SendRefused(f"The issue of {meta['issue']} is more than {MAX_AGE_DAYS} days old.")


def send_issue(folder: Path, mode: str, store, ses, settings: Settings, *, today: date, force: bool = False,
               sleep=time.sleep, lists: dict | None = None, log=print) -> Result:
    folder = Path(folder)
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    list_key, issue = meta.get("kind", "semana"), meta["issue"]
    check(meta, mode, settings, today, force)
    lists = lists if lists is not None else load_lists(everything=True)
    list_name = (lists.get(list_key) or {}).get("name_es", list_key)
    bodies = {lang: ((folder / f"mail-{lang}.html").read_text(encoding="utf-8"),
                     (folder / f"mail-{lang}.txt").read_text(encoding="utf-8")) for lang in ("es", "en")}
    readers = sorted(store.active(list_key), key=lambda r: r["id"])
    if mode == "test":
        readers = [r for r in readers if r.get("tester")]
        if not readers:
            raise SendRefused("No tester on the list: subscribe with the test address and confirm it first.")
    result = Result(mode, list_key, issue, readers=len(readers))
    todo = [r for r in readers if force or str(r.get(f"sent_{list_key}") or "") != issue]
    result.skipped = len(readers) - len(todo)
    if mode == "dry" or not todo:
        result.by_lang = _by_lang(todo)
        return result
    quota = ses.get_account().get("SendQuota") or {}
    left = float(quota.get("Max24HourSend", 0)) - float(quota.get("SentLast24Hours", 0))
    if mode == "all" and len(todo) > left:
        raise SendRefused(f"{len(todo)} readers but only {int(left)} emails left in the account's 24-hour quota.")
    pause = 1.1 / max(float(quota.get("MaxSendRate") or 1), 1.0)
    for reader in todo:
        lang = reader.get("lang") if reader.get("lang") in bodies else "es"
        values = links(_site(meta, lang), settings.api, reader, list_key)
        msg = message(meta, lang, *bodies[lang], reader["email"], values, settings, list_key, list_name)
        data = msg.as_bytes(policy=SMTP)
        for attempt in range(6):
            try:
                ses.send_email(Content={"Raw": {"Data": data}}, ConfigurationSetName=settings.configuration_set,
                               EmailTags=[{"Name": "list", "Value": list_key}, {"Name": "issue", "Value": issue}])
                store.mark_sent(reader["id"], list_key, issue)
                result.sent += 1
                result.by_lang[lang] = result.by_lang.get(lang, 0) + 1
                break
            except Exception as err:  # noqa: BLE001 - classified by its code, never printed (it can name the address)
                code = _code(err)
                if code in THROTTLED and attempt < 5:
                    sleep(2 ** attempt)
                    continue
                result.failed[code] = result.failed.get(code, 0) + 1
                if code in STOP:
                    result.stopped = code
                break
        if result.stopped:
            log(f"Stopped by {result.stopped} after {result.sent} emails.")
            break
        sleep(pause)
    return result


def _site(meta: dict, lang: str) -> str:
    web = (meta.get("web") or {}).get(lang) or ""
    cut = web.find("correo/")
    return web[:cut] if cut > 0 else "https://hridaykarnani.github.io/Latido/"


def _by_lang(readers: list[dict]) -> dict:
    counts: dict = {}
    for r in readers:
        lang = r.get("lang") or "es"
        counts[lang] = counts.get(lang, 0) + 1
    return counts


def record(folder: Path, result: Result, now: str) -> None:
    """After sending to everyone, the issue says so (meta.json ``sent``) and keeps the counts (sent.json)."""
    folder = Path(folder)
    (folder / "sent.json").write_text(json.dumps(result.summary() | {"at": now}, indent=2) + "\n", encoding="utf-8")
    meta_path = folder / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["sent"] = {"at": now, "sent": result.sent, "failed": sum(result.failed.values())}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
