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
- Minutes: published one or two weeks after the meeting, before the next one. The tone reads the Consejo's discussion and
  its analysis of the options: from the first numbered section after the attendance list to the section on the decision,
  which holds the votes (`minutes_sentences`). Running headers are dropped.
- Tone (`tone`): an adaptation of Apel and Blix Grimaldi (2012, "The information content of central bank minutes",
  Riksbank working paper 261), who count combinations of a subject (inflation, growth, the economy) with a word for its
  direction (rising, falling). Here each direction word (aumento, alza, mayor, subir; disminución, baja, menor) counts
  once, matched to the nearest subject in the same sentence within `WINDOW` words. A comparative next to another
  direction word modifies it instead (`COMPARATIVES`: "una debilidad mayor" is one dovish word, "un menor aumento" too,
  and "una reducción algo mayor" one dovish word across an adverb, `ADVERBS`). Before a word for size rather than
  direction ("no muestra mayores cambios", "en mayor medida", `MAGNITUDE`) a comparative counts for nothing. A negation
  in the four words before a direction word flips it ("la inversión no repuntaba", "no sería necesario aumentar la TPM",
  `NEGATIONS`), and two cancel ("no se descarta un aumento"). Names and set phrases are joined first, so their words are
  not read as a negation or a direction (`PHRASES`: "PIB no minero", "bienes no transables", "IPC sin volátiles", "no
  obstante"). A subject whose rise argues for a higher rate (inflation, activity, wages, credit, the TPM itself) makes a
  rise hawkish (+1) and a fall dovish (-1); for slack and the monetary impulse (holguras, desempleo, impulso, estímulo)
  the signs flip, and "un estímulo monetario adicional" is dovish. Impulses to demand that are not monetary ("el
  impulso externo", "un estímulo fiscal", "planes de estímulo") count with activity. A word for persistence is a rise
  only when it is inflation's ("la persistencia de la inflación"); elsewhere it only strengthens the direction word
  beside it ("una debilidad más persistente"). A change acting on another is one word ("reduciendo su contracción" is a
  rise, "reducir el elevado estímulo" one hawkish word). A few words carry a stance on their own when monetary policy is
  named near them (restrictiva +1, expansiva -1: "condiciones de crédito restrictivas" is about banks, not the Consejo),
  and desinflación (-1) always does. The score is (hawkish - dovish) / (hawkish + dovish), from -1 (all dovish) to +1
  (all hawkish), 0 when nothing matches. Each scored word also has a theme (`THEMES`: inflation, activity, slack,
  policy), and the themes' net counts over the same denominator add up to the tone (`by_theme`).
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
    # Impulses to demand that are not the monetary one (joined in PHRASES): more of them argues for a higher rate.
    "impulsoexterno": 1, "impulsofiscal": 1, "estimulofiscal": 1, "impulsoestatal": 1, "impulsoalgasto": 1,
    "impulsodelconsumo": 1, "impulsodelademanda": 1,
    "planesdeestimulo": 1, "paquetesdeestimulo": 1, "paquetedeestimulo": 1, "politicasdeestimulo": 1,
    "programasdeestimulo": 1, "medidasdeestimulo": 1,
}
# What each subject and stance word is about, for the decomposition of the tone.
THEMES: dict[str, str] = {
    **{w: "inflation" for w in ("inflacion", "inflaciones", "inflacionaria", "inflacionarias", "inflacionario",
                                "inflacionarios", "ipc", "subyacente", "salarios", "remuneraciones", "costos",
                                "desinflacion")},
    **{w: "activity" for w in ("actividad", "demanda", "consumo", "inversion", "crecimiento", "pib", "imacec", "empleo",
                               "credito", "economia", "mercadolaboral", "impulsoexterno", "impulsofiscal",
                               "estimulofiscal", "impulsoestatal", "impulsoalgasto", "impulsodelconsumo",
                               "impulsodelademanda", "planesdeestimulo",
                               "paquetesdeestimulo", "paquetedeestimulo", "politicasdeestimulo", "programasdeestimulo",
                               "medidasdeestimulo")},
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
PHRASES = [  # joined before the text is split into words (whole words only)
    ("tasa de interes de politica monetaria", "tpm"), ("tasa de politica monetaria", "tpm"),
    ("tasa de politica", "tpm"), ("mercado laboral", "mercadolaboral"), ("mercado del trabajo", "mercadolaboral"),
    ("por sobre", "porsobre"), ("por encima", "porencima"), ("por debajo", "pordebajo"),
    # Names and set phrases whose words would read as a negation: "PIB no minero", "IPC sin volátiles".
    ("no mineros", "nomineros"), ("no minero", "nominero"), ("no mineras", "nomineras"), ("no minera", "nominera"),
    ("no transables", "notransables"), ("no transable", "notransable"), ("no obstante", "noobstante"),
    ("no solo", "nosolo"), ("no solamente", "nosolamente"), ("sin volatiles", "sinvolatiles"),
    ("sin embargo", "sinembargo"),
    # Impulses to demand that are not the monetary impulse ("el impulso externo", "un estímulo fiscal").
    ("impulso externo", "impulsoexterno"), ("impulso fiscal", "impulsofiscal"), ("estimulo fiscal", "estimulofiscal"),
    ("impulso estatal", "impulsoestatal"), ("impulso al gasto", "impulsoalgasto"), ("impulso del gasto", "impulsoalgasto"),
    ("impulso del consumo", "impulsodelconsumo"), ("impulso de la demanda", "impulsodelademanda"),
    # The Banco Central's FCIC, "facilidad de crédito condicional al incremento de las colocaciones", is a name.
    ("condicional al incremento de las colocaciones", "fcic"),
    ("planes de estimulo", "planesdeestimulo"), ("paquetes de estimulo", "paquetesdeestimulo"),
    ("paquete de estimulo", "paquetedeestimulo"), ("politicas de estimulo", "politicasdeestimulo"),
    ("programas de estimulo", "programasdeestimulo"), ("medidas de estimulo", "medidasdeestimulo"),
]
_PHRASE_WORDS = sorted(((phrase.split(), joined) for phrase, joined in PHRASES), key=lambda p: -len(p[0]))
# Negations: an odd number of them in the NEG_WINDOW words before a direction word flips it. "Descartar" (to rule out)
# counts as one, and a negation in the three words before it as another ("no se descarta un aumento").
NEGATIONS = {"no", "ni", "nunca", "tampoco", "ningun", "ninguna", "ninguno", "jamas"}
RULE_OUT = "descart"
NEG_WINDOW = 4
# After a comparative, a word for size or detail makes it a matter of degree, not direction: "no muestra mayores
# cambios", "sin mayores novedades", "en mayor medida", "la mayor parte".
MAGNITUDE = {"cambio", "cambios", "variacion", "variaciones", "novedad", "novedades", "sorpresa", "sorpresas",
             "diferencia", "diferencias", "movimiento", "movimientos", "detalle", "detalles", "medida", "parte",
             "claridad", "relevancia", "importancia", "informacion", "precision", "frecuencia", "tamano", "plazo"}
# Persistence: a rise when it is inflation's ("la persistencia de la inflación"), otherwise it only strengthens the
# direction word beside it ("una debilidad más persistente"), like a comparative.
PERSIST = "persist"


def modifier(word: str) -> bool:
    """A comparative or a word for persistence, which folds into a direction word beside it."""
    return word in COMPARATIVES or word.startswith(PERSIST)


# A comparative folds into a direction word one adverb away too: "una reducción algo mayor", "un alza aún mayor".
ADVERBS = {"algo", "aun", "mas", "mucho", "muy", "bastante", "levemente", "ligeramente", "significativamente",
           "considerablemente", "incluso", "todavia"}
# A level adjective after a verb of change, an article between, belongs to the verb's object: "reducir el elevado
# estímulo" is one hawkish word, not a rise and a fall.
LEVELS = {"elevado", "elevada", "elevados", "elevadas", "alto", "alta", "altos", "altas"}
ARTICLES = {"el", "la", "los", "las", "un", "una", "unos", "unas", "su", "sus", "del", "al", "este", "esta", "dicho",
            "dicha"}
LINKS = ARTICLES | {"de"}  # what may sit between a change and the change it acts on
# "Un estímulo monetario adicional": more of the monetary impulse, so dovish, when no direction word sits beside it
# and monetary policy is named near it.
ADDITIONAL = {"adicional", "adicionales"}
IMPULSE = {"impulso", "estimulo"}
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
    return degarble("\n".join(page.extract_text() or "" for page in reader.pages))


# A few PDFs (the minutes of January and April 2024) set stretches of text in a font whose codes are the letters' less
# 0x21, with "Ä" for a space: "NOBHNMDRÄCDÄQDCTBHQ" reads "opciones de reducir". Such runs are decoded; ordinary
# Spanish text never holds an "Ä".
GARBLED = re.compile(r"(?:[^ \t\na-z]{0,40}Ä){3,}[^ \t\na-z]*")
GARBLED_MAP = {"Ä": " ", "Æ": "fi", "Ç": "fl", "·": "ñ", "¹": "ó", "´": "í", "¨": "á", "°": "é", "À": "ú", "»": "ú"}


def degarble(text: str) -> str:
    def fix(found: re.Match) -> str:
        return "".join(GARBLED_MAP.get(c, chr(ord(c) + 0x21) if ord(c) < 0x5E else c) for c in found.group(0))

    return GARBLED.sub(fix, text)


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


# ---------------------------------------------------------------- options

# The options the Consejo weighed (until 2017, the options the staff put to it): every sentence of the minutes' discussion
# that names an option ("opción", "alternativa", "el Consejo evaluó reducir...") and does not set it aside, read for
# each move and size it names. A size with no verb takes the direction of the verb before it, else the decision's
# ("la opción de 75 puntos base"). A move with no size is one step of 25 bp, but only when the decision moved 25 bp or
# less: in a cycle of large steps such a mention is about the direction, not an option. "La única opción plausible"
# said for the whole Consejo leaves only that one. The decision and a dissent's ask are always among the options, and
# no option goes against the direction of a decision that moved the rate.
OPTION_MENTION = re.compile(
    r"\bopci[oó]n(?:es)?\b|\balternativas?\b|\b(?:evalu[oó]|evaluaron|analiz[oó]|analizaron|consider[oó]|consideraron|"
    r"discuti[oó]|discutieron)\s+(?:la\s+posibilidad\s+de\s+)?(?:reducir|recortar|bajar|subir|aumentar|incrementar|mantener)",
    re.IGNORECASE)
OPTION_REJECTED = re.compile(
    r"\b(?:no|tampoco|nunca)\s+(?:\w+\s+){0,2}?(?:parec[ií]a|era|eran|resultaba|se\s+ve[ií]a|ser[ií]a|se\s+justificaba|"
    r"ten[ií]a|compart[ií]a|admit[ií]a|correspond[ií]a|consider[oó]|consideraba|consideraron)\s+(?:\w+\s+){0,3}?"
    r"(?:relevante|coherente|razonable|plausible|adecuad|apropiad|conveniente|v[aá]lid|sentido|necesari)"
    r"|(?P<out>descart|desech)|improcedente|se\s+podr[ií]a\s+argumentar|futuro|pr[oó]xim[ao]s?\s+(?:reuni|mes)|"
    r"siguientes?\s+reuni|alejarse|\bcuándo\b|comenzar\s+a|m[aá]s\s+adelante", re.IGNORECASE)
OPTION_ONLY = re.compile(r"[uú]nica\s+opci[oó]n|no\s+cab[ií]a\s+otra\s+opci[oó]n", re.IGNORECASE)
ONE_MEMBER = re.compile(r"^\W*(?:un|otro|otra|a\s+juicio\s+de\s+un|para\s+un|seg[uú]n\s+un)\s+consejer", re.IGNORECASE)
_STEP = re.compile(r"\b(\d{2,3})\s*(?:puntos?\s+base|pb|p\.b\.)|\b(\d{2,3})\s*(?=(?:\s*(?:,|o|y|ó)\s*(?:en\s+)?\d{2,3})+\s*"
                   r"(?:puntos?\s+base|pb))", re.IGNORECASE)
_STEP_WORDS = {"un cuarto de punto": 25, "medio punto": 50}
_MOVE_VERBS = {1: r"sub(?:ir|irla|irlas?)|aument(?:ar|arla)|increment(?:ar|arla)|elev(?:ar|arla)",
               -1: r"baj(?:ar|arla)|reduc(?:ir|irla)|recort(?:ar|arla)|dismin(?:uir|uirla)|rebaj(?:ar|arla)"}
_MOVE_NOUNS = {1: r"alzas?|aumentos?|incrementos?|subidas?",
               -1: r"bajas?|reducci[oó]n(?:es)?|recortes?|rebajas?|disminuci[oó]n(?:es)?"}
_IMPULSE_VERBS = {1: r"retir(?:ar|o)|reduc(?:ir|ci[oó]n)", -1: r"ampli(?:ar|aci[oó]n)|expandir|intensificar|aument(?:ar|o)"}
_HOLD = r"manten(?:er|erla|erse|ci[oó]n|imiento)|esperar"
_RATE_AFTER = re.compile(r"^\s*(?:(?:la|el)\s+)?(?:tasa|tpm)|^la\b|^\s*en\s+(?:\d|un\s+cuarto|medio)|^\s*\d{2,3}\s*(?:pb|puntos)",
                         re.IGNORECASE)
_RATE_NEAR = re.compile(r"^(?:\s*\S+){0,5}?\s*(?:(?:de|en)\s+(?:la\s+)?(?:tpm|tasa)\b|\d{2,3}\s*(?:pb|puntos))", re.IGNORECASE)
_IMPULSE_AFTER = re.compile(r"^(?:\s+\w+){0,3}?\s+(?:est[ií]mulo|impulso)", re.IGNORECASE)
_RISK_SIDE = re.compile(r"a\s+la\s+baja|al\s+alza", re.IGNORECASE)


def _moves(text: str) -> list[tuple[int, str, int]]:
    """(position, "move" or "size", value) in a stretch of text: moves of the policy rate with their direction (0 to
    hold), and sizes in basis points."""
    found: list[tuple[int, str, int]] = []
    taken: set[int] = set()
    for sign, pattern in _IMPULSE_VERBS.items():
        for m in re.finditer(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            if _IMPULSE_AFTER.match(text[m.end():m.end() + 60]):
                found.append((m.start(), "move", sign))
                taken.add(m.start())
    for sign, pattern in _MOVE_VERBS.items():
        for m in re.finditer(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            if m.start() not in taken and (m.group(0).lower().endswith(("la", "las"))
                                           or _RATE_AFTER.match(text[m.end():m.end() + 40])):
                found.append((m.start(), "move", sign))
    for sign, pattern in _MOVE_NOUNS.items():
        for m in re.finditer(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            if m.start() in taken or _RISK_SIDE.search(text[max(0, m.start() - 6):m.end() + 3]):
                continue  # "riesgos a la baja", "sorpresas al alza"
            if _RATE_NEAR.match(text[m.end():m.end() + 60]):
                found.append((m.start(), "move", sign))
    for m in re.finditer(rf"\b(?:{_HOLD})\b", text, re.IGNORECASE):
        word = m.group(0).lower()
        before = text[max(0, m.start() - 30):m.start()].lower()
        if word == "esperar":
            if re.search(r"(?:alternativa|opci[oó]n)\s+(?:\w+\s+){0,2}era\s*$", before):
                found.append((m.start(), "move", 0))
            continue
        if word in ("mantenerla", "mantención", "mantencion", "mantenimiento") \
                or _RATE_AFTER.match(text[m.end():m.end() + 40]) \
                or re.search(r"(?:opci[oó]n(?:es)?\s+(?:de|:)?|era|eran|\(i+\)|:|\bo)\s*$", before):
            found.append((m.start(), "move", 0))
    for m in _STEP.finditer(text):
        found.append((m.start(), "size", int(m.group(1) or m.group(2))))
    low = text.lower()
    for phrase, bp in _STEP_WORDS.items():
        found += [(m.start(), "size", bp) for m in re.finditer(phrase, low)]
    return sorted(found)


def _sentence_options(text: str, decision: int) -> list[int]:
    default = (decision > 0) - (decision < 0)
    out: list[int] = []
    sign, pending = None, None
    for _, kind, value in _moves(text):
        if kind == "move":
            if pending and abs(decision) <= 25:
                out.append(pending * 25)  # a move with no size, in a time of 25 bp steps
            sign, pending = value, (value or None)
            if value == 0:
                out.append(0)
        else:
            direction_ = sign if sign else default
            if direction_:
                out.append(direction_ * value)
            pending = None
    if pending and abs(decision) <= 25:
        out.append(pending * 25)
    return out


def _sets_aside(sentence: str) -> bool:
    for m in OPTION_REJECTED.finditer(sentence):
        if m.group("out") and re.search(r"\b(?:no|ni|sin)\b(?:\s+\w+){0,3}\s*$", sentence[max(0, m.start() - 30):m.start()],
                                         re.IGNORECASE):
            continue  # "no debía ser descartada", "no se podía descartar": not set aside
        return True
    return False


def minutes_options(text: str, decision: int, dissent: int | None = None) -> list[int]:
    """The options a meeting's minutes say were weighed, as changes in basis points (0 to hold), sorted, with the
    decision and a dissent's ask among them."""
    found: list[int] = []
    only = None
    body = text
    ends = list(MINUTES_END.finditer(text))
    if ends:
        body = text[:ends[-1].start()]
    for sentence in sentences([_join_lines(MINUTES_HEADER.sub(" ", body))]):
        mention = OPTION_MENTION.search(sentence)
        if not mention or _sets_aside(sentence):
            continue
        named = _sentence_options(sentence[max(0, mention.start() - 60):], decision)
        if not named:
            continue
        if OPTION_ONLY.search(sentence) and not ONE_MEMBER.search(sentence) and len(set(named)) == 1:
            only = named[0]
        found += named
    options = {only} if only is not None else set(found)
    options |= {decision} | ({dissent} if dissent is not None else set())
    if decision:
        options = {o for o in options if o == 0 or (o > 0) == (decision > 0)}
    return sorted(options)


def options_lean(options: list[int]) -> int:
    """+1 when the options weighed lean to a higher rate (their average above zero), -1 to a lower one, 0 otherwise."""
    if not options:
        return 0
    mean = sum(options) / len(options)
    return (mean > 0) - (mean < 0)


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


def _spans(sentence: str) -> list[tuple[str, int, int]]:
    """The sentence's words, folded (no accents, lower case), each with where it sits in the sentence (start and end
    characters), names and set phrases joined into one word (PHRASES)."""
    raw = [(part, m.start(), m.end()) for m in re.finditer(r"\w+", sentence)
           for part in re.findall(r"[a-z]+", _fold(m.group(0)))]
    out, i = [], 0
    while i < len(raw):
        for phrase, joined in _PHRASE_WORDS:
            n = len(phrase)
            if [w for w, _, _ in raw[i:i + n]] == phrase:
                out.append((joined, raw[i][1], raw[i + n - 1][2]))
                i += n
                break
        else:
            out.append(raw[i])
            i += 1
    return out


def words(sentence: str) -> list[str]:
    return [w for w, _, _ in _spans(sentence)]


def negated(tokens: list[str], i: int) -> bool:
    """Whether the word at i is negated: an odd number of negations in the NEG_WINDOW words before it, a "descartar"
    counting as one and a negation in the three words before the "descartar" as another."""
    start = max(0, i - NEG_WINDOW)
    count = 0
    for j in range(start, i):
        word = tokens[j]
        if word in NEGATIONS:
            count += 1
        elif word.startswith(RULE_OUT):
            count += 1 + sum(1 for v in tokens[max(0, j - 3):start] if v in NEGATIONS)
    return count % 2 == 1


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
    return [(word, topic, sign) for sentence in sentences(paragraphs) for word, topic, sign, _ in _score(sentence)]


def phrases(paragraphs: list[str]) -> list[tuple[str, int]]:
    """Every scored word as the words of the text it was read from: from an article before the subject or the direction
    word to the last of them ("la inflación ha aumentado", "el deterioro del mercado laboral"), with its sign."""
    out = []
    for sentence in sentences(paragraphs):
        for _, _, sign, (start, end) in _score(sentence):
            out.append((" ".join(sentence[start:end].split()), sign))
    return out


def _score(sentence: str) -> list[tuple[str, str, int, tuple[int, int]]]:
    """The scored words of one sentence, each with the characters it was read from."""
    found = []
    spans = _spans(sentence)
    tokens = [w for w, _, _ in spans]
    signs = [direction(w) for w in tokens]
    reach = [[i] for i in range(len(tokens))]  # where each word sits, and the words folded into it
    # A comparative before a word for size is about degree: "no muestra mayores cambios" has no direction.
    for i, word in enumerate(tokens):
        if word in COMPARATIVES and i + 1 < len(tokens) and tokens[i + 1] in MAGNITUDE:
            signs[i] = 0
    # "Reducir el elevado estímulo": the level adjective is part of what the verb changes.
    for i, word in enumerate(tokens):
        if word in LEVELS and i >= 2 and tokens[i - 1] in ARTICLES and signs[i - 2] and tokens[i - 2] not in LEVELS:
            signs[i] = 0
    # A change acting on another ("reduciendo su contracción", "la moderación del alza", "un aumento de la caída"),
    # with only articles or "de" between, is one word with the product of their signs, kept on the first.
    for i in range(len(tokens)):
        if not signs[i] or tokens[i] in COMPARATIVES or tokens[i] in LEVELS:
            continue
        for j in range(i + 1, min(len(tokens), i + 4)):
            if signs[j] and tokens[j] not in COMPARATIVES and tokens[j] not in LEVELS:
                if all(tokens[k] in LINKS for k in range(i + 1, j)):
                    signs[i] *= signs[j]
                    signs[j] = 0
                    reach[i] += reach[j]
                break
            if tokens[j] not in LINKS:
                break
    # A comparative beside another direction word folds into it: "mayor caída" is one fall, "menor aumento" one
    # smaller rise (dovish), "menor caída" one smaller fall (hawkish), also across an adverb ("algo mayor").
    for i, word in enumerate(tokens):
        if modifier(word) and signs[i]:
            for j, between in ((i + 1, None), (i - 1, None), (i + 2, i + 1), (i - 2, i - 1)):
                if not 0 <= j < len(tokens) or (between is not None and tokens[between] not in ADVERBS):
                    continue
                # Into a plain direction word, or a comparative into a word for persistence ("mayor persistencia").
                target = tokens[j]
                if signs[j] and (not modifier(target) or (word in COMPARATIVES and target.startswith(PERSIST))):
                    signs[j] *= signs[i]
                    signs[i] = 0
                    reach[j] += reach[i]
                    break

    def nearest(i: int, among=TOPICS) -> tuple[str, int] | tuple[None, None]:
        # The nearest subject to the word or to a word folded into it, the one before on a tie ("la inflación ha
        # seguido disminuyendo y la actividad").
        near = [(abs(j - k), j > k, tokens[j], j) for k in reach[i]
                for j in range(max(0, k - WINDOW), min(len(tokens), k + WINDOW + 1))
                if j not in reach[i] and tokens[j] in among]
        return min(near)[2:] if near else (None, None)

    def where(i: int, j: int | None) -> tuple[int, int]:
        # From the first to the last word read, with an article up to two words before ("la inflación").
        places = reach[i] + ([j] if j is not None else [])
        first, last = min(places), max(places)
        for k in (first - 1, first - 2):
            if k >= 0 and tokens[k] in ARTICLES:
                first = k
                break
        return spans[first][1], spans[last][2]

    for i, word in enumerate(tokens):
        flip = -1 if negated(tokens, i) else 1
        if word in STANCE:
            around = tokens[max(0, i - WINDOW):i + WINDOW + 1]
            if word in ALWAYS or POLICY.intersection(around):
                near = [j for j in range(max(0, i - WINDOW), min(len(tokens), i + WINDOW + 1)) if tokens[j] in POLICY]
                found.append((word, "", STANCE[word] * flip, where(i, min(near, key=lambda j: abs(j - i)) if near
                                                                   else None)))
            continue
        if word in ADDITIONAL:
            beside = [j for j in (i - 1, i + 1) if 0 <= j < len(tokens) and signs[j]]
            topic, at = nearest(i, IMPULSE)
            if not beside and topic and POLICY.intersection(tokens[max(0, i - WINDOW):i + WINDOW + 1]):
                found.append((word, topic, TOPICS[topic] * flip, where(i, at)))
            continue
        sign = signs[i]
        if not sign:
            continue
        topic, at = nearest(i)
        if topic and word.startswith(PERSIST) and THEMES.get(topic) != "inflation":
            continue  # "persistían dudas", "brechas que persistían": persistence is read for inflation only
        if topic:
            found.append((word, topic, sign * TOPICS[topic] * flip, where(i, at)))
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
