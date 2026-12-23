"""The Coordinador Eléctrico Nacional's public information API (SIP): electricity generated in Chile, by day.

Requests go to https://sipub.api.coordinador.cl/<backend>/<function>?user_key=<key> (the API's own description, in
its Swagger spec at portal.api.coordinador.cl/swagger/spec/sip.json). The key comes only from the environment
(CEN_SIP_KEY), travels in the query string like the BDE token, and is removed from every message with ``redact``.
The API answers 401 when no key is sent and 403 when the key is not valid for it; the gateway lets through about one
request every 3 to 4 seconds and answers 429 to the rest, so calls are spaced and retried.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

import requests

BASE = "https://sipub.api.coordinador.cl"
KEY_ENV = "CEN_SIP_KEY"
USER_AGENT = "ChileLatido/0.1 (+https://github.com/hridaykarnani/Latido)"
SPACING = 4.0  # seconds between requests
_KEY_IN_URL = re.compile(r"(user_key=)[^&\s'\"]+")

STATUS_MEANING = {
    401: "the API says no key was sent",
    403: "the API says this key is not valid for the public information API (SIP)",
    429: "too many requests",
}


def redact(text: str, key: str | None = None) -> str:
    """Remove the key from a message, as a literal and as a URL parameter."""
    if not text:
        return text
    if key:
        text = text.replace(key, "***")
    return _KEY_IN_URL.sub(r"\1***", text)


def get_key() -> str:
    return os.environ.get(KEY_ENV, "").strip()


@dataclass
class Answer:
    status: int
    data: object = None
    error: str = ""


class CENClient:
    def __init__(self, key: str, session: requests.Session | None = None, spacing: float = SPACING, retries: int = 4):
        if not key:
            raise ValueError(f"{KEY_ENV} is not set")
        self._key = key
        self.session = session or requests.Session()
        self.spacing = spacing
        self.retries = retries
        self._last = 0.0

    def get(self, path: str, **params) -> Answer:
        """GET BASE + path with the key; JSON on success. Never raises with the key in the message."""
        url = BASE + path
        for attempt in range(self.retries + 1):
            wait = self._last + self.spacing - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                response = self.session.get(url, params={**params, "user_key": self._key}, timeout=60,
                                            headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            except requests.RequestException as exc:  # the message may carry the URL: redact, do not chain
                error = redact(f"{type(exc).__name__}: {exc}", self._key)
                if attempt == self.retries:
                    return Answer(0, None, error)
                continue
            if response.status_code == 429 and attempt < self.retries:
                time.sleep(self.spacing * (attempt + 1))
                continue
            if response.status_code != 200:
                return Answer(response.status_code, None, STATUS_MEANING.get(response.status_code, response.reason or ""))
            try:
                return Answer(200, response.json())
            except ValueError:
                return Answer(200, None, "the answer was not JSON")
        return Answer(429, None, STATUS_MEANING[429])


def daily_total(answer: Answer) -> tuple[float | None, dict]:
    """Total generation of a getDailySum answer and its parts by technology (the schema names no fields, so numbers
    are read from a mapping or from a list of rows with one text and one number each)."""
    data = answer.data
    parts: dict[str, float] = {}
    rows = data.get("data", data) if isinstance(data, dict) else data
    if isinstance(rows, dict):
        for name, value in rows.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                parts[str(name)] = float(value)
    elif isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            texts = [v for v in row.values() if isinstance(v, str)]
            numbers = [v for v in row.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if texts and numbers:
                parts[texts[0]] = parts.get(texts[0], 0.0) + float(numbers[-1])
    return (sum(parts.values()) if parts else None), parts
