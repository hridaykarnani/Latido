"""The email pages under correo/, in Spanish and English: sign up, confirm, preferences and unsubscribe.

correo/ is always built: the sign-up form (open to everyone once registry/mail.json says ``signup``, reachable with
?prueba=1 for tests before that) and the issues sent so far (their web copies, chilelatido.mail.archive). The three
pages the emails link to, correo/confirmar/, correo/preferencias/ and correo/baja/, are built once the reader API
exists (``api`` in registry/mail.json, aws/latido-mail.yaml). They are kept out of search engines and the sitemap.

Every text is here and in site/templates/correo.html.j2, in both languages. site/static/correo.js only reads the
reader's token from the address (after the #), calls the reader API (chilelatido/mail/readers.py) and shows the
message that fits.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from chilelatido.mail.readers import load_lists
from chilelatido.mail.send import Settings, load_settings
from chilelatido.site.fmt import F


@dataclass
class Choice:
    key: str
    name: str
    when: str
    about: str


@dataclass
class Issue:
    day: str
    subject: str
    href: str  # relative to correo/


@dataclass
class MailPage:
    kind: str  # subscribe, confirm, prefs, unsub
    title: str
    intro: str
    api: str
    live: bool  # sign-up open to everyone
    choices: list[Choice]
    labels: dict
    messages: dict  # state -> text, shown by correo.js
    issues: list[Issue] = field(default_factory=list)
    privacy: list[str] = field(default_factory=list)


def choices(f: F, lists: dict) -> list[Choice]:
    lang = f.lang.code
    return [Choice(k, r[f"name_{lang}"], r[f"when_{lang}"], r[f"about_{lang}"]) for k, r in lists.items()]


def issues(f: F, emails_root: Path, kind: str = "semana") -> list[Issue]:
    """The issues kept so far, newest first, each linking to its web copy in the reader's language."""
    found = []
    for meta_path in sorted((emails_root / kind).glob("*/meta.json"), reverse=True):
        folder = meta_path.parent
        if not (folder / "index.html").exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        lang = f.lang.code
        subject = (meta.get("subject") or {}).get(lang) or ""
        href = f"{kind}/{folder.name}/" + ("en/" if lang == "en" and (folder / "en" / "index.html").exists() else "")
        found.append(Issue(f.long_day(pd.Timestamp(folder.name).date()), subject, href))
    return found


def privacy(f: F) -> list[str]:
    t = f.t
    return [
        t("Guardamos tu dirección, el idioma, los correos que elegiste y las fechas en que te suscribiste y confirmaste. "
          "Los datos están en Amazon Web Services, en Estados Unidos, y solo se usan para enviarte estos correos.",
          "We keep your address, your language, the emails you chose and the dates you subscribed and confirmed. The "
          "data are stored with Amazon Web Services, in the United States, and used only to send you these emails."),
        t("No los compartimos ni los vendemos, y no medimos si abres los correos o haces clic en sus enlaces.",
          "We do not share or sell them, and we do not track whether you open the emails or click their links."),
        t("Cada correo trae enlaces para darte de baja con un clic, cambiar tus preferencias o borrar tus datos. También "
          "puedes responder cualquier correo para pedirlo.",
          "Every email has links to unsubscribe in one click, change your preferences or erase your data. You can also "
          "reply to any email to ask."),
    ]


def _common(f: F) -> dict:
    t = f.t
    return {
        "lang_legend": t("Idioma de los correos", "Language of the emails"),
        "spanish": "Español", "english": "English",
        "lists_legend": t("Correos", "Emails"),
        "manage": t("Cambiar mis correos", "Change my emails"),
        "subscribe_again": t("Suscribirme de nuevo", "Subscribe again"),
        "privacy": t("Qué datos guardamos", "What we keep"),
        "nojs": t("Esta página necesita JavaScript. Si no puedes activarlo, responde a cualquier correo de Latido y lo "
                  "hacemos por ti.",
                  "This page needs JavaScript. If you cannot turn it on, reply to any Latido email and we will do it "
                  "for you."),
    }


def subscribe_page(f: F, settings: Settings, lists: dict, emails_root: Path) -> MailPage:
    t = f.t
    live = bool(settings.api and settings.signup)
    intro = (t("Datos de la semana llega los sábados con las cifras que se publicaron, los mercados y lo que viene. Es "
               "gratis y te puedes dar de baja cuando quieras.",
               "This week's data arrives on Saturdays with the figures that came out, the markets and what comes next. "
               "It is free and you can unsubscribe whenever you like.") if live else
             t("Pronto podrás recibir Datos de la semana por correo, los sábados. Mientras tanto, aquí están los números "
               "publicados.",
               "Soon you will be able to get This week's data by email, on Saturdays. Meanwhile, here are the issues "
               "published so far."))
    labels = _common(f) | {
        "email": t("Correo electrónico", "Email"),
        "submit": t("Suscribirme", "Subscribe"),
        "note": t("Te enviaremos un correo para confirmar la suscripción.",
                  "We will send you an email to confirm the subscription."),
        "trap": t("No completes este campo", "Leave this field empty"),
        "issues": t("Números anteriores", "Past issues"),
        "none": t("Todavía no se ha publicado ningún número.", "No issue has been published yet."),
        "test": t("Formulario de prueba: mientras el envío no esté abierto, solo las direcciones verificadas reciben la "
                  "confirmación.",
                  "Test form: until sending opens, only verified addresses receive the confirmation."),
    }
    messages = {
        "revisa": t("Revisa tu correo: te enviamos un enlace para confirmar. Si no llega en unos minutos, mira en la "
                    "carpeta de spam.",
                    "Check your inbox: we sent you a link to confirm. If it does not arrive in a few minutes, look in "
                    "the spam folder."),
        "invalido": t("Esa dirección no parece válida. Revísala e inténtalo de nuevo.",
                      "That address does not look valid. Check it and try again."),
        "elige": t("Elige al menos un correo.", "Choose at least one email."),
        "error": t("No pudimos registrar la suscripción. Inténtalo de nuevo en unos minutos.",
                   "We could not record the subscription. Please try again in a few minutes."),
    }
    return MailPage("subscribe", t("Correo", "Email"), intro, settings.api, live, choices(f, lists), labels, messages,
                    issues(f, emails_root), privacy(f))


def confirm_page(f: F, settings: Settings, lists: dict) -> MailPage:
    t = f.t
    labels = _common(f) | {"button": t("Confirmar la suscripción", "Confirm the subscription")}
    messages = {
        "ready": t("Falta un paso: confirma que esta dirección es tuya.", "One step left: confirm this address is yours."),
        "working": t("Confirmando.", "Confirming."),
        "done": t("Listo. Tu suscripción está confirmada.", "Done. Your subscription is confirmed."),
        "expired": t("Este enlace ya no sirve porque la dirección se dio de baja después. Para volver, suscríbete de nuevo.",
                     "This link no longer works because the address unsubscribed later. To come back, subscribe again."),
        "invalid": t("Este enlace no es válido. Revisa que esté completo o suscríbete de nuevo.",
                     "This link is not valid. Check that it is complete, or subscribe again."),
        "error": t("Algo falló. Inténtalo de nuevo en unos minutos.", "Something went wrong. Please try again in a few minutes."),
    }
    return MailPage("confirm", t("Confirma tu suscripción", "Confirm your subscription"),
                    t("Un clic más y empiezas a recibir los correos que elegiste.",
                      "One more click and you start getting the emails you chose."),
                    settings.api, bool(settings.signup), choices(f, lists), labels, messages)


def prefs_page(f: F, settings: Settings, lists: dict) -> MailPage:
    t = f.t
    labels = _common(f) | {
        "address": t("Dirección", "Address"),
        "save": t("Guardar", "Save"),
        "leave": t("Darme de baja de todo", "Unsubscribe from everything"),
        "erase": t("Borrar mis datos", "Erase my data"),
        "erase_confirm": t("Esto borra tu dirección y tus preferencias de la lista. ¿Seguro?",
                           "This erases your address and preferences from the list. Are you sure?"),
        "erase_yes": t("Sí, borrar", "Yes, erase"),
        "erase_no": t("No", "No"),
    }
    messages = {
        "loading": t("Cargando tus preferencias.", "Loading your preferences."),
        "saved": t("Guardado.", "Saved."),
        "off": t("Ahora no recibes correos de Latido. Elige alguno y guarda para volver.",
                 "You do not get any Latido emails now. Choose one and save to come back."),
        "erased": t("Borramos tus datos. Para volver a recibir correos, suscríbete de nuevo.",
                    "Your data are erased. To get emails again, subscribe again."),
        "invalid": t("Este enlace no es válido. Usa el enlace de un correo reciente de Latido.",
                     "This link is not valid. Use the link in a recent Latido email."),
        "error": t("Algo falló. Inténtalo de nuevo en unos minutos.", "Something went wrong. Please try again in a few minutes."),
    }
    return MailPage("prefs", t("Tus correos", "Your emails"),
                    t("Elige qué correos de Latido recibes y en qué idioma.",
                      "Choose which Latido emails you get and in which language."),
                    settings.api, bool(settings.signup), choices(f, lists), labels, messages, privacy=privacy(f))


def unsub_page(f: F, settings: Settings, lists: dict) -> MailPage:
    t = f.t
    labels = _common(f) | {
        "button": t("Darme de baja", "Unsubscribe"),
        "ask_all": t("¿Dejar de recibir todos los correos de Latido?", "Stop getting all Latido emails?"),
        "done_all": t("Listo. Ya no recibirás correos de Latido.", "Done. You will not get Latido emails anymore."),
        "ask": {c.key: t(f"¿Dejar de recibir {c.name}?", f"Stop getting {c.name}?") for c in choices(f, lists)},
        "done": {c.key: t(f"Listo. Ya no recibirás {c.name}.", f"Done. You will not get {c.name} anymore.")
                 for c in choices(f, lists)},
    }
    messages = {
        "working": t("Un momento.", "One moment."),
        "invalid": t("Este enlace no es válido. Usa el enlace de un correo reciente de Latido.",
                     "This link is not valid. Use the link in a recent Latido email."),
        "error": t("Algo falló. Inténtalo de nuevo en unos minutos.", "Something went wrong. Please try again in a few minutes."),
    }
    return MailPage("unsub", t("Darse de baja", "Unsubscribe"),
                    t("Con un clic dejas de recibir el correo que elegiste. Puedes volver cuando quieras.",
                      "One click and you stop getting the email you chose. You can come back whenever you like."),
                    settings.api, bool(settings.signup), choices(f, lists), labels, messages)


def mail_pages(settings: Settings | None = None, lists: dict | None = None):
    """The pages to write: (slug, page builder taking an F, title, description, kept out of search engines)."""
    settings = settings or load_settings()
    lists = lists if lists is not None else load_lists()
    from chilelatido.mail.archive import EMAILS

    pages = [("correo", lambda f: subscribe_page(f, settings, lists, EMAILS), "Correo | Latido",
              "Datos de la semana, el correo de Latido: suscripción y números anteriores.",
              not (settings.api and settings.signup))]
    if settings.api:
        pages += [
            ("correo/confirmar", lambda f: confirm_page(f, settings, lists), "Confirma tu suscripción | Latido",
             "Confirmación de la suscripción a los correos de Latido.", True),
            ("correo/preferencias", lambda f: prefs_page(f, settings, lists), "Tus correos | Latido",
             "Preferencias de los correos de Latido.", True),
            ("correo/baja", lambda f: unsub_page(f, settings, lists), "Darse de baja | Latido",
             "Darse de baja de los correos de Latido.", True),
        ]
    return pages
