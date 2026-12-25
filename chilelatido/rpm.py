"""The Banco Central's monetary policy statements (comunicados de la Reunión de Política Monetaria, RPM): where they are,
a reader for each statement's date, decision and vote, and a dictionary score of its tone.

- Statements: one page per regular meeting, https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-<mes>-<año>,
  with the meeting's month and year in Spanish (`statement_url`). The page has the meeting's date ("miércoles, 31 de
  enero de 2024"), the decision ("acordó mantener la tasa de interés de política monetaria en 4,75%", "acordó reducir la
  tasa ... en 100 puntos base, hasta 7,25%"), how the Consejo voted, and the statement's paragraphs. A month without a
  meeting gives a page without a statement (`parse_statement` returns None). Extraordinary meetings (March 16, 2020)
  have other addresses and are left out.
- Tone (`tone`): an adaptation of Apel and Blix Grimaldi (2012, "The information content of central bank minutes",
  Riksbank working paper 261), who count combinations of a subject (inflation, growth, the economy) with a word for its
  direction (rising, falling). Here each direction word (aumento, alza, mayor; disminución, baja, menor) counts once,
  matched to the nearest subject in the same sentence within `WINDOW` words. A subject whose rise argues for a higher
  rate (inflation, activity, wages, credit, the TPM itself) makes a rise hawkish (+1) and a fall dovish (-1); for slack
  and the monetary impulse (holguras, desempleo, impulso, estímulo) the signs flip. A few words carry a stance on their
  own when monetary policy is named near them (restrictiva +1, expansiva -1: "condiciones de crédito restrictivas" is
  about banks, not the Consejo), and desinflación (-1) always does. The score is (hawkish - dovish) / (hawkish + dovish), from -1
  (all dovish) to +1 (all hawkish), 0 when nothing matches. The decision's paragraph, with the vote, is left out (the
  score reads the reasoning, not the decision), and so are the closing lines on when the minutes come out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from chilelatido.calendar import MONTHS, _fold

PAGE = "https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-{month}-{year}"
START = 2010  # the first year whose months are tried

# Subjects: +1 when a rise argues for a higher policy rate, -1 when a rise argues for a lower one.
TOPICS: dict[str, int] = {
    "inflacion": 1, "inflaciones": 1, "inflacionaria": 1, "inflacionarias": 1, "inflacionario": 1,
    "inflacionarios": 1, "ipc": 1, "subyacente": 1, "salarios": 1, "remuneraciones": 1, "costos": 1,
    "actividad": 1, "demanda": 1, "consumo": 1, "inversion": 1, "crecimiento": 1, "pib": 1, "imacec": 1, "empleo": 1,
    "credito": 1, "economia": 1, "mercadolaboral": 1,
    "tpm": 1,
    "holguras": -1, "holgura": -1, "desempleo": -1, "desocupacion": -1, "impulso": -1, "estimulo": -1,
}
# Direction words, after accents are dropped: exact words, then prefixes.
UP_WORDS = {"alza", "alzas", "mayor", "mayores", "superior", "superiores", "porsobre", "porencima"}
UP_PREFIXES = ("aument", "increment", "elevad", "elevar", "elevaci", "acelera", "repunt", "persist")
DOWN_WORDS = {"baja", "bajas", "bajado", "bajar", "bajando", "bajos", "menor", "menores", "inferior", "inferiores",
              "pordebajo", "caida", "caidas", "cayo", "cayeron", "caer", "cae", "caen", "caido"}
DOWN_PREFIXES = ("dismin", "reduc", "recort", "desaceler", "debil", "deterior", "contracc", "modera", "retroce", "retir")
# Words that carry a stance by themselves.
STANCE: dict[str, int] = {
    "restrictiva": 1, "restrictivo": 1, "restrictivas": 1, "restrictivos": 1, "contractiva": 1, "contractivo": 1,
    "expansiva": -1, "expansivo": -1, "expansivas": -1, "expansivos": -1, "desinflacion": -1,
}
POLICY = {"monetaria", "monetario", "monetarias", "monetarios", "tpm"}  # a stance word counts only near one of these
ALWAYS = {"desinflacion"}
PHRASES = [  # joined before the text is split into words
    ("tasa de interes de politica monetaria", "tpm"), ("tasa de politica monetaria", "tpm"),
    ("tasa de politica", "tpm"), ("mercado laboral", "mercadolaboral"), ("mercado del trabajo", "mercadolaboral"),
    ("por sobre", "porsobre"), ("por encima", "porencima"), ("por debajo", "pordebajo"),
]
WINDOW = 4
BOILERPLATE = ("se publicara", "proxima reunion", "comunicado respectivo")

DATE = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de|del)\s+(\d{4})", re.IGNORECASE)
ACTION = re.compile(r"acord[oó]\s+(mantener|reducir|recortar|disminuir|bajar|rebajar|incrementar|aumentar|subir|"
                    r"elevar)\s+(?:la\s+)?(?:tasa|tpm)", re.IGNORECASE)
CUTS = {"reducir", "recortar", "disminuir", "bajar", "rebajar"}
HIKES = {"incrementar", "aumentar", "subir", "elevar"}
STEP = re.compile(r"en\s+(\d+)\s+puntos\s+base", re.IGNORECASE)
TO_LEVEL = re.compile(r"hasta\s+(?:un\s+)?(\d+(?:,\d+)?)\s*%", re.IGNORECASE)
HOLD_LEVEL = re.compile(r"(?:monetaria|tpm)\s+en\s+(?:un\s+)?(\d+(?:,\d+)?)\s*%", re.IGNORECASE)
DISSENT = re.compile(r"vot(?:ó|o|aron)\s+por\s+(mantener|reducir|recortar|disminuir|bajar|rebajar|incrementar|"
                     r"aumentar|subir|elevar)([^.]*)", re.IGNORECASE)


def statement_url(year: int, month: int) -> str:
    return PAGE.format(month=MONTHS[month - 1], year=year)


@dataclass
class Statement:
    url: str
    date: pd.Timestamp
    action: str  # "hold", "cut" or "hike"
    change_bp: int  # the decision's change, basis points (0 when the rate was held)
    level: float | None  # the policy rate the statement gives, %
    unanimous: bool | None  # None when the statement does not say
    dissent_bp: int | None  # the change a dissenting vote asked for, basis points (None without a dissent)
    paragraphs: list[str] = field(default_factory=list)  # the reasoning: no decision, no closing lines

    @property
    def dissent(self) -> str:
        """'hawkish' when the dissent asked for a higher rate than the decision, 'dovish' for a lower one."""
        if self.dissent_bp is None:
            return ""
        return "hawkish" if self.dissent_bp > self.change_bp else "dovish" if self.dissent_bp < self.change_bp else ""


def _number(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def parse_decision(text: str) -> tuple[str, int, float | None] | None:
    """('hold' | 'cut' | 'hike', change in basis points, the rate it gives) from the decision's sentence."""
    found = ACTION.search(text)
    if not found:
        return None
    verb = found.group(1).lower()
    rest = text[found.start():]
    sentence = rest.split(". ")[0]
    if verb == "mantener":
        level = HOLD_LEVEL.search(sentence)
        return "hold", 0, _number(level.group(1)) if level else None
    step = STEP.search(sentence)
    level = TO_LEVEL.search(sentence)
    size = int(step.group(1)) if step else 0
    action = "cut" if verb in CUTS else "hike"
    return action, -size if action == "cut" else size, _number(level.group(1)) if level else None


def parse_vote(text: str, change_bp: int) -> tuple[bool | None, int | None]:
    """Whether the decision was unanimous, and the change a dissenting vote asked for (the first one, basis points)."""
    folded = _fold(text)
    if "unanimidad" in folded:
        return True, None
    found = DISSENT.search(text)
    if not found:
        return (False, None) if "voto favorable" in folded else (None, None)
    verb = found.group(1).lower()
    if verb == "mantener":
        return False, 0
    step = STEP.search(found.group(2))
    size = int(step.group(1)) if step else None
    if size is None:
        return False, None
    return False, -size if verb in CUTS else size


def parse_statement(html: str, url: str) -> Statement | None:
    """The statement on a comunicado-rpm page, or None when the page holds none (a month without a meeting)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    boxes = [b for b in soup.select("div.container-corp") if "acord" in b.get_text() and "Política Monetaria" in
             b.get_text()]
    if not boxes:
        return None
    box = max(boxes, key=lambda b: len(b.get_text()))
    when = box.select_one("p.fs-2")
    date = _date(when.get_text(" ", strip=True) if when else "") or _date(box.get_text(" ", strip=True))
    blocks = []
    head = box.select_one("h2")
    if head is not None:
        blocks.append(head.get_text(" ", strip=True))
    body = box.select_one("div.mb-6")
    if body is not None:
        for tag in body.find_all("br"):
            tag.replace_with("\n")
        for paragraph in body.find_all(["p", "li"]) or [body]:
            blocks.extend(line.strip() for line in paragraph.get_text("").split("\n"))
    blocks = [" ".join(b.split()) for b in blocks if b and b.strip()]
    first = next((i for i, b in enumerate(blocks) if ACTION.search(b)), None)
    if first is None or date is None:
        return None
    decision = parse_decision(blocks[first])
    if decision is None:
        return None
    action, change, level = decision
    unanimous, dissent = parse_vote(blocks[first], change)
    paragraphs = [b for i, b in enumerate(blocks) if i > first and not any(w in _fold(b) for w in BOILERPLATE)]
    return Statement(url, date, action, change, level, unanimous, dissent, paragraphs)


# The documentation page links each statement of the current year as a PDF ("Comunicado RPM enero 2026.pdf"); in 2026
# most statements have no comunicado-rpm page.
DOCS = "https://www.bcentral.cl/es/areas/politica-monetaria/reunion-de-politica-monetaria-rpm/documentacion-rpm"
PDF_LINK = re.compile(r'href="([^"]*/Comunicado(?:\+|%20| )RPM(?:\+|%20| )([A-Za-z]+)(?:\+|%20| )(\d{4})\.pdf[^"]*)"',
                      re.IGNORECASE)
VOTE_WORDS = ("unanimidad", "voto", "votó", "votaron", "decisión", "asimismo")


def statement_pdfs(html: str) -> dict[str, str]:
    """{'2026-01': address} for the statement PDFs a documentation page links to."""
    from urllib.parse import urljoin

    out = {}
    for link, month, year in PDF_LINK.findall(html):
        name = _fold(month)
        name = "septiembre" if name == "setiembre" else name
        if name in MONTHS:
            out[f"{int(year)}-{MONTHS.index(name) + 1:02d}"] = urljoin(DOCS, link.replace("&amp;", "&"))
    return out


def pdf_statement_text(data: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_statement_text(text: str, url: str) -> Statement | None:
    """A statement from its PDF's text: the same decision, vote and reasoning as `parse_statement` reads from a page.
    Lines are joined, so the reasoning comes as sentences rather than paragraphs (the tone reads sentences)."""
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    text = " ".join(text.split())
    found = ACTION.search(text)
    if not found:
        return None
    date = _date(text[:found.start()]) or _date(text)
    if date is None:
        return None
    rest = sentences([text[found.start():]])
    decision_block = [rest[0]]
    for sentence in rest[1:4]:
        if any(w in _fold(sentence) for w in (_fold(v) for v in VOTE_WORDS)):
            decision_block.append(sentence)
        else:
            break
    decision = parse_decision(" ".join(decision_block))
    if decision is None:
        return None
    action, change, level = decision
    unanimous, dissent = parse_vote(" ".join(decision_block), change)
    reasoning = [x for x in rest[len(decision_block):] if not any(w in _fold(x) for w in BOILERPLATE)]
    return Statement(url, date, action, change, level, unanimous, dissent, reasoning)


def _date(text: str) -> pd.Timestamp | None:
    found = DATE.search(text or "")
    if not found:
        return None
    day, month, year = found.groups()
    month = _fold(month)
    if month == "setiembre":
        month = "septiembre"
    if month not in MONTHS:
        return None
    return pd.Timestamp(int(year), MONTHS.index(month) + 1, int(day))


# ---------------------------------------------------------------- tone


def words(sentence: str) -> list[str]:
    text = _fold(sentence)
    for phrase, joined in PHRASES:
        text = text.replace(phrase, joined)
    return re.findall(r"[a-zñ]+", text)


def direction(word: str) -> int:
    if word in UP_WORDS or word.startswith(UP_PREFIXES):
        return 1
    if word in DOWN_WORDS or word.startswith(DOWN_PREFIXES):
        return -1
    return 0


def sentences(paragraphs: list[str]) -> list[str]:
    out = []
    for paragraph in paragraphs:
        out.extend(s for s in re.split(r"(?<=[.;:])\s+(?=[A-ZÁÉÍÓÚÑ¿])", paragraph) if s.strip())
    return out


def matches(paragraphs: list[str]) -> list[tuple[str, str, int]]:
    """Every scored word: (direction or stance word, the subject it was matched to or '', +1 hawkish or -1 dovish)."""
    found = []
    for sentence in sentences(paragraphs):
        tokens = words(sentence)
        for i, word in enumerate(tokens):
            if word in STANCE:
                around = tokens[max(0, i - WINDOW):i + WINDOW + 1]
                if word in ALWAYS or POLICY.intersection(around):
                    found.append((word, "", STANCE[word]))
                continue
            sign = direction(word)
            if not sign:
                continue
            # The nearest subject, the one before on a tie ("la inflación ha seguido disminuyendo y la actividad").
            near = [(abs(j - i), j > i, tokens[j]) for j in range(max(0, i - WINDOW), min(len(tokens), i + WINDOW + 1))
                    if j != i and tokens[j] in TOPICS]
            if near:
                topic = min(near)[2]
                found.append((word, topic, sign * TOPICS[topic]))
    return found


def tone(paragraphs: list[str]) -> tuple[int, int, float]:
    """(hawkish words, dovish words, (hawkish - dovish) / (hawkish + dovish))."""
    signs = [s for _, _, s in matches(paragraphs)]
    hawkish, dovish = sum(1 for s in signs if s > 0), sum(1 for s in signs if s < 0)
    total = hawkish + dovish
    return hawkish, dovish, (hawkish - dovish) / total if total else 0.0
