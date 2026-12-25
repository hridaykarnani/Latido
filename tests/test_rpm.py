"""The Banco Central's monetary policy statements: addresses, the reader and the tone score (chilelatido.rpm). Offline,
on synthetic pages that copy the layout of the comunicado-rpm pages (tests/fixtures/rpm)."""

from pathlib import Path

import pandas as pd

from chilelatido.rpm import (
    degarble,
    matches,
    minutes_options,
    options_lean,
    parse_decision,
    parse_statement,
    parse_vote,
    statement_url,
    tone,
    words,
)

FIXTURES = Path(__file__).parent / "fixtures" / "rpm"


def page(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_statement_addresses_name_the_month_in_spanish():
    assert statement_url(2024, 1).endswith("/comunicado-rpm-enero-2024")
    assert statement_url(2025, 9).endswith("/comunicado-rpm-septiembre-2025")


def test_a_cut_with_a_dissent():
    s = parse_statement(page("statement_cut_synthetic.html"), "u")
    assert s.date == pd.Timestamp("2031-03-26")
    assert (s.action, s.change_bp, s.level) == ("cut", -50, 3.25)
    assert s.unanimous is False and s.dissent_bp == -25 and s.dissent == "hawkish"
    # The decision and the closing lines are not part of the reasoning that gets scored.
    assert not any("acordó" in p or "publicará" in p for p in s.paragraphs)
    assert len(s.paragraphs) == 3


def test_a_hold_whose_decision_sits_in_the_body():
    s = parse_statement(page("statement_hold_synthetic.html"), "u")
    assert s.date == pd.Timestamp("2031-09-09")
    assert (s.action, s.change_bp, s.level, s.unanimous, s.dissent_bp) == ("hold", 0, 4.75, True, None)
    assert s.paragraphs == [("La inflación subyacente se ubica por encima de lo esperado y los salarios muestran un "
                             "mayor crecimiento.")]


def test_a_month_without_a_meeting_has_no_statement():
    assert parse_statement(page("no_statement_synthetic.html"), "u") is None


def test_decisions_and_votes():
    assert parse_decision("el Consejo acordó incrementar la tasa de interés de política monetaria en 150 puntos base, "
                          "hasta 5,5%. La decisión") == ("hike", 150, 5.5)
    assert parse_decision("acordó mantener la tasa de interés de política monetaria en 0,50%.") == ("hold", 0, 0.5)
    assert parse_decision("acordó una medida de liquidez") is None
    assert parse_vote("La decisión fue adoptada por la unanimidad de los Consejeros presentes.", 0) == (True, None)
    assert parse_vote("Los Consejeros votaron por mantener la TPM.", -25) == (False, 0)


def test_the_tone_reads_direction_words_beside_their_subjects():
    s = parse_statement(page("statement_cut_synthetic.html"), "u")
    found = matches(s.paragraphs)
    # disminuyendo + inflación, menor + actividad, mayores + holguras (slack: more is dovish), reducciones + TPM: all
    # dovish. "restrictiva" counts beside "política monetaria" (+1); the credit survey's "restrictivas" does not.
    assert sorted(found) == sorted([("disminuyendo", "inflacion", -1), ("menor", "actividad", -1),
                                    ("mayores", "holguras", -1), ("reducciones", "tpm", -1), ("restrictiva", "", 1)])
    assert tone(s.paragraphs) == (1, 4, -0.6)
    hold = parse_statement(page("statement_hold_synthetic.html"), "u")
    assert tone(hold.paragraphs) == (2, 0, 1.0)


def test_phrases_are_joined_before_matching():
    assert words("La Tasa de Política Monetaria, por sobre lo previsto") == ["la", "tpm", "porsobre", "lo",
                                                                             "previsto"]
    assert tone([]) == (0, 0, 0.0)


def scored(sentence: str) -> list[tuple[str, str, int]]:
    return sorted(matches([sentence]))


def test_a_negation_flips_the_word_after_it_and_two_cancel():
    # Synthetic sentences in the statements' style.
    assert scored("La inversión no repuntaba en el trimestre.") == [("repuntaba", "inversion", -1)]
    assert scored("En el escenario base no sería necesario aumentar la TPM.") == [("aumentar", "tpm", -1)]
    assert scored("Se descarta un aumento de la TPM.") == [("aumento", "tpm", -1)]
    assert scored("No se descarta un aumento de la TPM.") == [("aumento", "tpm", 1)]
    assert scored("No hay que descartar que la inflación aumente.") == [("aumente", "inflacion", 1)]


def test_names_with_a_negation_in_them_are_not_negations():
    # "PIB no minero" and "IPC sin volátiles" are names: the fall and the rise keep their sign.
    assert scored("El PIB no minero cayó respecto del trimestre previo.") == [("cayo", "pib", -1)]
    assert scored("La inflación del IPC sin volátiles subió a 4%.") == [("subio", "ipc", 1)]
    assert words("Sin embargo, no obstante") == ["sinembargo", "noobstante"]


def test_a_comparative_before_a_word_for_size_has_no_direction():
    assert scored("El crecimiento de los salarios no muestra mayores cambios respecto del mes previo.") == []
    assert scored("La inflación subyacente no tuvo mayores sorpresas.") == []
    assert scored("Mayores presiones inflacionarias de corto plazo.") == [("mayores", "inflacionarias", 1)]


def test_a_change_acting_on_another_is_one_word():
    # Reducing a contraction is a rise; reducing the high stimulus is one hawkish word, not a rise and a fall.
    assert scored("Los créditos de consumo siguieron reduciendo su contracción anual.") == [("reduciendo", "consumo", 1)]
    assert scored("La convergencia requerirá reducir el elevado estímulo monetario actual.") == [
        ("reducir", "estimulo", 1)]
    # A comparative folds into a direction word one adverb away: a somewhat larger cut is one dovish word.
    assert scored("La TPM acumulará una reducción algo mayor a la prevista.") == [("reduccion", "tpm", -1)]


def test_persistence_is_a_rise_for_inflation_only():
    assert scored("Persiste el riesgo de una mayor persistencia de la inflación.") == [
        ("persistencia", "inflacion", 1)]
    assert scored("Persistían dudas sobre la actividad global.") == []
    assert scored("Una debilidad más persistente de la economía.") == [("debilidad", "economia", -1)]


def test_impulses_to_demand_are_not_the_monetary_impulse():
    # More monetary stimulus is dovish, a weaker external impulse too (less demand), an additional fiscal one is not
    # read as monetary.
    assert scored("Podría requerir un estímulo monetario adicional.") == [("adicional", "estimulo", -1)]
    assert scored("La disminución del impulso externo previsto.") == [("disminucion", "impulsoexterno", -1)]
    assert scored("El impulso adicional al gasto privado representa un cambio relevante.") == []
    assert scored("Un menor impulso del consumo de los hogares.") == [("menor", "impulsodelconsumo", -1)]
    assert scored("Crédito a empresas de menor tamaño.") == []


def test_the_documentation_table_lists_each_meetings_documents():
    from chilelatido.rpm import docs_year_url, parse_docs

    # Synthetic answer in the layout of the year filter's JSON: rows keyed by number, some empty, links as plain text.
    text = ('[{"data":{"1":{"1":"4 de diciembre de 2031","2":"https://www.bcentral.cl/documents/1/rpm04122031.pdf/x?'
            'version=1.1&t=1","3":"https://www.bcentral.cl/documents/2/Minuta_RPM_diciembre_2031.pdf/y","4":"","5":""},'
            '"2":{"1":"22 y 23 de Octubre de 2031","2":"https://www.bcentral.cl/documents/3/rpm23102031.pdf/z",'
            '"3":"{}","4":"{}","5":"{}"},"3":{},"4":{"1":"12 de Febrero 2031","2":"","3":""}},"tab":"tab1",'
            '"inicio":0,"fin":12,"vieneMas1":"no"}]')
    meetings, more = parse_docs(text)
    assert not more
    assert [m.date for m in meetings] == [pd.Timestamp("2031-12-04"), pd.Timestamp("2031-10-23"),
                                          pd.Timestamp("2031-02-12")]
    assert meetings[0].statement.endswith("rpm04122031.pdf/x?version=1.1&t=1")
    assert meetings[0].minutes.endswith("Minuta_RPM_diciembre_2031.pdf/y")
    assert meetings[1].minutes == "" and meetings[2].statement == ""
    url = docs_year_url(2019)
    assert "p_p_resource_id=filtrar" in url and url.endswith("anioFiltro11=2019") and "cantPag11=0" in url


def test_the_minutes_discussion_runs_from_the_first_section_to_the_decision():
    from chilelatido.rpm import by_theme, matches, minutes_sentences

    text = ("MINUTA REUNIÓN DE POLÍTICA MONETARIA\nDICIEMBRE 2031\n2\nREUNIÓN DE POLÍTICA MONETARIA\nAsisten la "
            "Presidenta y los Consejeros.\n1. Antecedentes\nLa inflación había aumentado más de lo previsto.\n"
            "MINUTA REUNIÓN DE POLÍTICA MONETARIA\nDICIEMBRE 2031\n3\nLa actividad mostraba una debilidad mayor.\n"
            "2. Análisis de las opciones\nVarios Consejeros consideraron que subir la TPM era lo adecuado.\n"
            "3. Decisión de política monetaria\nLos Consejeros votaron por aumentar la TPM en 25 puntos base.\n")
    body = minutes_sentences(text)  # synthetic text in the layout of a minutes PDF
    assert body[0].startswith("Antecedentes La inflación")
    assert not any("MINUTA" in s or "votaron" in s or "Asisten" in s for s in body)
    found = matches(body)
    assert sorted(found) == sorted([("aumentado", "inflacion", 1), ("debilidad", "actividad", -1),
                                    ("subir", "tpm", 1)])
    parts = by_theme(found)
    assert parts == {"inflation": 1 / 3, "activity": -1 / 3, "slack": 0.0, "policy": 1 / 3}
    assert abs(sum(parts.values()) - 1 / 3) < 1e-12  # the themes add up to the tone, (2 - 1) / 3


def test_a_statement_read_from_its_pdf_text():
    from chilelatido.rpm import parse_statement_text

    text = ("COMUNICADO DE PRENSA\nReunión de Política Monetaria\nSantiago, 27 de enero de 2031\nEn su Reunión de "
            "Política Monetaria, el Consejo del Banco Central de Chile acordó mantener la tasa de interés de\npolítica "
            "monetaria en 4,50%. La decisión fue adoptada por la unanimidad de sus miembros.\nLa inflación ha seguido "
            "disminu-\nyendo y la actividad muestra un menor dinamismo. El Consejo estima que la TPM tendrá reducciones "
            "adicionales.\nLa Minuta correspondiente a esta Reunión se publicará el jueves 12 de febrero de 2031.\n")
    s = parse_statement_text(text, "u")  # synthetic text in the layout of a statement PDF
    assert (s.date, s.action, s.level, s.unanimous) == (pd.Timestamp("2031-01-27"), "hold", 4.5, True)
    assert parse_statement_text(text, "u", pd.Timestamp("2031-01-28")).date == pd.Timestamp("2031-01-28")
    assert s.paragraphs == ["La inflación ha seguido disminuyendo y la actividad muestra un menor dinamismo.",
                            "El Consejo estima que la TPM tendrá reducciones adicionales."]
    assert tone(s.paragraphs) == (0, 3, -1.0)


def minutes(analysis: str) -> str:
    """A synthetic minutes: the discussion of the options, then the decision's section (left out of the reading)."""
    return ("2. Análisis de las opciones de política monetaria Todos los Consejeros coincidieron en que el escenario era "
            "desafiante. " + analysis + " 3. Decisión de política monetaria El Consejo acordó por unanimidad mantener la "
            "TPM. Un Consejero votó por subir la TPM en 75 puntos base.")


def test_the_options_the_minutes_weighed():
    # Synthetic sentences in the minutes' style.
    assert minutes_options(minutes("En consecuencia, las opciones plausibles para esta Reunión eran: (i) mantener la TPM "
                                   "en 4,5%; o (ii) reducirla en 25 puntos base, hasta 4,25%."), 0) == [-25, 0]
    assert minutes_options(minutes("Concordante con ello, se analizaron tres opciones: (i) aumentar la TPM en 50pb; (ii) "
                                   "aumentarla en 75pb; (iii) aumentarla en 100pb."), 75) == [50, 75, 100]
    # A size with no verb takes the decision's direction, and the decision and a dissent are always among them.
    assert minutes_options(minutes("Respecto de la opción de 50 puntos base, esta perdía relevancia."), -75) == [-75, -50]
    assert minutes_options(minutes("Varios Consejeros consideraron plausible la opción de mantener la TPM en 4,5%."),
                           25, 50) == [0, 25, 50]


def test_options_set_aside_or_left_to_one_member_do_not_count():
    text = minutes("Todos los Consejeros concordaron en que la única opción plausible era mantener la TPM en 5%. Un "
                   "Consejero señaló que podía ser válido revisar la opción de una pequeña baja de la TPM en 25 puntos "
                   "base. La opción de subirla, por otro lado, no era coherente con una economía débil.")
    assert minutes_options(text, 0) == [0]
    # "Riesgos a la baja" is about risks, not a cut, and nothing against a move's direction counts.
    assert minutes_options(minutes("La opción de mantener se justificaba en la presencia de riesgos a la baja en la "
                                   "actividad."), 0) == [0]
    assert minutes_options(minutes("Las opciones eran subir la TPM en 25 puntos base o bajarla en 25 puntos base."),
                           25) == [25]
    # "No debía ser descartada" keeps an option in.
    assert minutes_options(minutes("La opción de mantener la TPM en 3% no debía ser descartada de plano."), 25) == [0, 25]


def test_the_options_lean_by_their_average():
    assert options_lean([0, 25]) == 1 and options_lean([-25, 0]) == -1
    assert options_lean([0]) == 0 and options_lean([-25, 0, 25]) == 0 and options_lean([]) == 0


def test_a_garbled_font_is_decoded():
    # Some PDFs write letters 0x21 below their code with "Ä" for a space (synthetic sample built the same way).
    plain = "todos los Consejeros manifestaron que las opciones de reducir la TPM en 75 o 100 pb eran plausibles."
    garbled = "".join("Ä" if c == " " else chr(ord(c) - 0x21) for c in plain)
    assert degarble(garbled) == plain
    assert degarble("La inflación ha aumentado.") == "La inflación ha aumentado."
