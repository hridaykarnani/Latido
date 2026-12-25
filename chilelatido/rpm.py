"""The Banco Central's monetary policy meetings (Reunión de Política Monetaria, RPM): where their statements and minutes
are, a reader for each statement's date, decision and vote, and a dictionary score of the tone of statements and minutes.

- Documents: the documentation page (`DOCS`) has a year filter, a Liferay resource (`docs_year_url`) that answers with
  JSON: one row per meeting from 2015, with its date ("22 y 23 de Octubre de 2019": the decision is on the last day), the
  statement (comunicado) and the minutes (minuta) as links, PDFs for most years (`parse_docs`). Statements also have a page
  from December 2019, https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-<mes>-<año> (`statement_url`,
  `parse_statement`), used when a meeting's row has no statement link.
- Statements: the decision ("acordó mantener la tasa de interés de política monetaria en 4,75%", "acordó reducir la tasa
  ... en 100 puntos base, hasta 7,25%", `parse_decision`), how the Consejo voted and what a dissent asked for
  (`parse_vote`), and the reasoning: the paragraphs after the decision, without the closing lines on when the minutes
  come out (`parse_statement_text` for a PDF's text, which takes the meeting's date from the documentation table).
- Minutes: published about two weeks after the meeting, before the next one. The tone reads the Consejo's discussion and
  its analysis of the options: from the first numbered section after the attendance list to the section on the decision,
  which holds the votes (`minutes_sentences`). Running headers are dropped.
- Tone (`tone`): an adaptation of Apel and Blix Grimaldi (2012, "The information content of central bank minutes",
  Riksbank working paper 261), who count combinations of a subject (inflation, growth, the economy) with a word for its
  direction (rising, falling). Here each direction word (aumento, alza, mayor, subir; disminución, baja, menor) counts
  once, matched to the nearest subject in the same sentence within `WINDOW` words. A comparative next to another
  direction word modifies it instead (`COMPARATIVES`: "una debilidad mayor" is one dovish word, "un menor aumento" too). A subject whose rise argues for a
  higher rate (inflation, activity, wages, credit, the TPM itself) makes a rise hawkish (+1) and a fall dovish (-1); for
  slack and the monetary impulse (holguras, desempleo, impulso, estímulo) the signs flip. A few words carry a stance on
  their own when monetary policy is named near them (restrictiva +1, expansiva -1: "condiciones de crédito
  restrictivas" is about banks, not the Consejo), and desinflación (-1) always does. The score is (hawkish - dovish) /
  (hawkish + dovish), from -1 (all dovish) to +1 (all hawkish), 0 when nothing matches. Each scored word also has a
  theme (`THEMES`: inflation, activity, slack, policy), and the themes' net counts over the same denominator add up to
  the tone (`by_theme`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlencode

import pandas as pd

from chilelatido.calendar import MONTHS, _fold

PAGE = "https://www.bcentral.cl/contenido/-/detalle/comunicado-rpm-{month}-{year}"
DOCS = "https://www.bcentral.cl/es/areas/politica-monetaria/reunion-de-politica-monetaria-rpm/documentacion-rpm"
DOCS_FILTER = (DOCS + "?p_p_id=BcentralFiltroPorAnio_INSTANCE_LMCbpr6NoiPq&p_p_lifecycle=2&p_p_state=normal"
               "&p_p_mode=view&p_p_resource_id=filtrar&p_p_cacheability=cacheLevelPage")
DOCS_START = 2015  # the year filter's first year
PAGES_START = pd.Timestamp("2019-12-01")  # statement pages exist from here

# Subjects: +1 when a rise argues for a higher policy rate, -1 when a rise argues for a lower one.
TOPICS: dict[str, int] = {
    "inflacion": 1, "inflaciones": 1, "inflacionaria": 1, "inflacionarias": 1, "inflacionario": 1,
    "inflacionarios": 1, "ipc": 1, "subyacente": 1, "salarios": 1, "remuneraciones": 1, "costos": 1,
    "actividad": 1, "demanda": 1, "consumo": 1, "inversion": 1, "crecimiento": 1, "pib": 1, "imacec": 1, "empleo": 1,
    "credito": 1, "economia": 1, "mercadolaboral": 1,
    "tpm": 1,
    "holguras": -1, "holgura": -1, "desempleo": -1, "desocupacion": -1, "impulso": -1, "estimulo": -1,
}
# What each subject and stance word is about, for the decomposition of the tone.
THEMES: dict[str, str] = {
    **{w: "inflation" for w in ("inflacion", "inflaciones", "inflacionaria", "inflacionarias", "inflacionario",
                                "inflacionarios", "ipc", "subyacente", "salarios", "remuneraciones", "costos",
                                "desinflacion")},
    **{w: "activity" for w in ("actividad", "demanda", "consumo", "inversion", "crecimiento", "pib", "imacec", "empleo",
                               "credito", "economia", "mercadolaboral")},
    **{w: "slack" for w in ("holguras", "holgura", "desempleo", "desocupacion")},
    **{w: "policy" for w in ("tpm", "impulso", "estimulo", "restrictiva", "restrictivo", "restrictivas", "restrictivos",
                             "contractiva", "contractivo", "expansiva", "expansivo", "expansivas", "expansivos")},
}
THEME_ORDER = ["inflation", "activity", "slack", "policy"]
# Direction words, after accents are dropped: exact words, then prefixes.
UP_WORDS = {"alza", "alzas", "mayor", "mayores", "superior", "superiores", "porsobre", "porencima", "alta", "altas",
            "alto", "altos", "subir", "subio", "subida", "subidas", "subiendo", "subiera", "subieran", "suba", "suban",
            "sube", "suben", "subira", "subiran"}
UP_PREFIXES = ("aument", "increment", "elevad", "elevar", "elevaci", "acelera", "repunt", "persist", "robust")
DOWN_WORDS = {"baja", "bajas", "bajado", "bajar", "bajando", "bajos", "bajara", "bajaran", "bajaron", "menor",
              "menores", "inferior", "inferiores", "pordebajo", "caida", "caidas", "cayo", "cayeron", "caer", "cae",
              "caen", "caido"}
DOWN_PREFIXES = ("dismin", "reduc", "recort", "rebaj", "desaceler", "debil", "deterior", "contracc", "contraid",
                 "contrajo", "contraer", "modera", "retroce", "retir", "descens", "descend")
# Comparatives: next to another direction word they modify it rather than the subject ("una debilidad mayor", "un
# menor aumento"), so the two count once, with the product of their signs.
COMPARATIVES = {"mayor", "mayores", "menor", "menores", "superior", "superiores", "inferior", "inferiores", "alta",
                "altas", "alto", "altos"}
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

DATE = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de\s+|del\s+)?(\d{4})", re.IGNORECASE)
ACTION = re.compile(r"acord[oó](?:\s*,[^,.]{0,80},)?\s+(mantener|reducir|recortar|disminuir|bajar|rebajar|incrementar|"
                    r"aumentar|subir|elevar)\s+(?:la\s+)?(?:tasa|tpm)", re.IGNORECASE)  # "acordó, por unanimidad, mantener"
CUTS = {"reducir", "recortar", "disminuir", "bajar", "rebajar"}
HIKES = {"incrementar", "aumentar", "subir", "elevar"}
STEP = re.compile(r"en\s+(\d+)\s+puntos\s+base", re.IGNORECASE)
TO_LEVEL = re.compile(r"hasta\s+(?:un\s+)?(\d+(?:,\d+)?)\s*%", re.IGNORECASE)
HOLD_LEVEL = re.compile(r"(?:monetaria|tpm)\s+en\s+(?:un\s+)?(\d+(?:,\d+)?)\s*%", re.IGNORECASE)
DISSENT = re.compile(r"vot(?:ó|o|aron)\s+por\s+(mantener|reducir|recortar|disminuir|bajar|rebajar|incrementar|"
                     r"aumentar|subir|elevar)([^.]*)", re.IGNORECASE)
VOTE_WORDS = ("unanimidad", "voto", "votó", "votaron", "decisión", "asimismo")
# Minutes: the running header on each page, the first numbered section and the decision's section.
MINUTES_HEADER = re.compile(r"MINUTA\s+(?:DE\s+LA\s+)?REUNI[ÓO]N\s+DE\s+POL[ÍI]TICA\s+MONETARIA\s*[A-ZÁÉÍÓÚ]*\s*(?:DE\s+)?"
                            r"(?:\d{4})?\s*(?:\d{1,2}(?=\s))?")
MINUTES_START = re.compile(r"(?:^|\s)1\.\s+[A-ZÁÉÍÓÚ]")
MINUTES_END = re.compile(r"(?:^|\s)\d\.\s+(?:Decisi[óo]n|Acuerdo)\s+de\s+(?:la\s+)?pol[íi]tica\s+monetaria", re.IGNORECASE)


def statement_url(year: int, month: int) -> str:
    return PAGE.format(month=MONTHS[month - 1], year=year)


def docs_year_url(year: int, start: int = 0, end: int = 12) -> str:
    """The documentation page's year filter: the meetings of one year, rows ``start`` to ``end``."""
    return DOCS_FILTER + "&" + urlencode([
        ("cmd1", "filtro11"), ("cantPag11", start), ("cantPag1Fin1", end), ("cantPag21", 12), ("cantPag2Fin1", 24),
        ("cantPag31", 12), ("cantPag3Fin1", 24), ("anioFiltro11", year)])


@dataclass
class Meeting:
    date: pd.Timestamp
    statement: str  # link, or "" when the row has none
    minutes: str


def parse_docs(text: str) -> tuple[list[Meeting], bool]:
    """The meetings in one answer of the year filter, and whether it says more rows follow."""
    data = json.loads(text)
    block = data[0] if isinstance(data, list) and data else data
    if not isinstance(block, dict):
        return [], False
    rows = block.get("data") or {}
    items = rows.values() if isinstance(rows, dict) else rows
    out = []
    for row in items:
        if not isinstance(row, dict) or not row:
            continue
        date = _date(str(row.get("1", "")))
        if date is None:
            continue

        def link(key: str, row: dict = row) -> str:
            value = str(row.get(key) or "").strip()
            return value.replace("&amp;", "&") if value.startswith("http") else ""

        out.append(Meeting(date, link("2"), link("3")))
    more = str(block.get("vieneMas1", "no")).strip().lower() in ("si", "sí")
    return out, more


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


def pdf_text(data: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _join_lines(text: str) -> str:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return " ".join(text.split())


def parse_statement_text(text: str, url: str, date: pd.Timestamp | None = None) -> Statement | None:
    """A statement from its PDF's text: the same decision, vote and reasoning as `parse_statement` reads from a page.
    Lines are joined, so the reasoning comes as sentences rather than paragraphs (the tone reads sentences). ``date``,
    the meeting's date from the documentation table, takes the place of the first date in the text."""
    text = _join_lines(text)
    found = ACTION.search(text)
    if not found:
        return None
    date = date or _date(text[:found.start()]) or _date(text)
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


def minutes_sentences(text: str) -> list[str]:
    """The sentences of a minutes' discussion: from the first numbered section after the attendance list up to the
    section on the decision (the votes), without the running headers. Empty when the text has no such sections."""
    text = MINUTES_HEADER.sub(" ", text)
    text = _join_lines(text)
    start = MINUTES_START.search(text)
    if not start:
        return []
    ends = list(MINUTES_END.finditer(text, start.end()))
    body = text[start.start():ends[-1].start()] if ends else text[start.start():]
    return [s for s in sentences([body]) if len(s.split()) >= 4]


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
    try:
        return pd.Timestamp(int(year), MONTHS.index(month) + 1, int(day))
    except ValueError:
        return None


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
        signs = [direction(w) for w in tokens]
        # A comparative beside another direction word folds into it: "mayor caída" is one fall, "menor aumento" one
        # smaller rise (dovish), "menor caída" one smaller fall (hawkish).
        for i, word in enumerate(tokens):
            if word in COMPARATIVES and signs[i]:
                for j in (i + 1, i - 1):
                    if 0 <= j < len(tokens) and signs[j] and tokens[j] not in COMPARATIVES:
                        signs[j] *= signs[i]
                        signs[i] = 0
                        break
        for i, word in enumerate(tokens):
            if word in STANCE:
                around = tokens[max(0, i - WINDOW):i + WINDOW + 1]
                if word in ALWAYS or POLICY.intersection(around):
                    found.append((word, "", STANCE[word]))
                continue
            sign = signs[i]
            if not sign:
                continue
            # The nearest subject, the one before on a tie ("la inflación ha seguido disminuyendo y la actividad").
            near = [(abs(j - i), j > i, tokens[j]) for j in range(max(0, i - WINDOW), min(len(tokens), i + WINDOW + 1))
                    if j != i and tokens[j] in TOPICS]
            if near:
                topic = min(near)[2]
                found.append((word, topic, sign * TOPICS[topic]))
    return found


def theme(word: str, topic: str) -> str:
    """The theme a scored word belongs to: its subject's, or the stance word's own."""
    return THEMES.get(topic or word, "policy")


def tone(paragraphs: list[str]) -> tuple[int, int, float]:
    """(hawkish words, dovish words, (hawkish - dovish) / (hawkish + dovish))."""
    signs = [s for _, _, s in matches(paragraphs)]
    hawkish, dovish = sum(1 for s in signs if s > 0), sum(1 for s in signs if s < 0)
    total = hawkish + dovish
    return hawkish, dovish, (hawkish - dovish) / total if total else 0.0


def by_theme(found: list[tuple[str, str, int]]) -> dict[str, float]:
    """Each theme's net count over all scored words: the parts add up to the tone."""
    total = len(found)
    out = dict.fromkeys(THEME_ORDER, 0.0)
    if not total:
        return out
    for word, topic, sign in found:
        out[theme(word, topic)] += sign / total
    return out
