"""Checks every email must pass before it goes out.

``problems`` returns what is wrong with an email's visible text (empty when it may go): a semicolon (CLAUDE.md rule 14),
the word Econvitals (rule 15), a forecast of the Banco Central's or the Fed's decisions (rule 13), a number that is not
among the week's figures (``numbers``: the text an AI writes may only repeat figures it was given), or a placeholder
left unfilled in a copy meant for a reader.
"""

from __future__ import annotations

import re

# Future-tense verbs that would predict a decision. Readings describe what the numbers did.
FORECASTS = re.compile(
    r"\b(subir[aá]n?|bajar[aá]n?|recortar[aá]n?|mantendr[aá]n?|aumentar[aá]n?|reducir[aá]n?|elevar[aá]n?|"
    r"will\s+(raise|cut|hold|lower|hike|keep|increase|reduce))\b", re.IGNORECASE)
NUMBER = re.compile(r"[+−-]?\d[\d.,]*")


URL = re.compile(r"https?://\S+")


def _numbers(text: str) -> set[str]:
    out = set()
    for token in NUMBER.findall(URL.sub(" ", text)):
        token = token.strip(".,").lstrip("+−-")
        if token:
            out.add(token)
    return out


def unknown_numbers(text: str, allowed: list[str]) -> set[str]:
    """Numbers in ``text`` that appear in none of the ``allowed`` strings (the week's figures and labels)."""
    known = set()
    for s in allowed:
        known |= _numbers(s)
    return {n for n in _numbers(text) if n not in known}


def problems(text: str, allowed: list[str] | None = None, reader_copy: bool = False) -> list[str]:
    out = []
    if ";" in text:
        at = text.index(";")
        out.append(f"semicolon: …{text[max(0, at - 40):at + 10]}…")
    if re.search(r"econvitals", text, re.IGNORECASE):
        out.append("mentions Econvitals")
    found = FORECASTS.search(text)
    if found:
        out.append(f"forecast: {found.group(0)}")
    if allowed is not None:
        extra = unknown_numbers(text, allowed)
        if extra:
            out.append(f"numbers not in the week's figures: {', '.join(sorted(extra))}")
    if reader_copy and re.search(r"\{\{\s*\w+\s*\}\}", text):
        out.append("a placeholder is still unfilled")
    return out
