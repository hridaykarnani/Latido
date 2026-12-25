"""The Banco Central's monetary policy statements: addresses, the reader and the tone score (chilelatido.rpm). Offline,
on synthetic pages that copy the layout of the comunicado-rpm pages (tests/fixtures/rpm)."""

from pathlib import Path

import pandas as pd

from chilelatido.rpm import matches, parse_decision, parse_statement, parse_vote, statement_url, tone, words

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
