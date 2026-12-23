"""Offline tests for the CEN client (chilelatido/cen.py). The key and the answers here are synthetic."""

import requests

from chilelatido.cen import CENClient, daily_total, redact

KEY = "synthetic0key0123456789abcdef"


class FakeResponse:
    def __init__(self, status, payload=None, reason=""):
        self.status_code, self._payload, self.reason = status, payload, reason

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload


class FakeSession:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append((url, dict(params or {})))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_redact_removes_the_key_everywhere():
    text = f"GET https://sipub.api.coordinador.cl/x?date=2026-12-21&user_key={KEY} failed; key {KEY}"
    out = redact(text, KEY)
    assert KEY not in out and "user_key=***" in out


def test_errors_never_carry_the_key():
    session = FakeSession([requests.ConnectionError(f"https://sipub.api.coordinador.cl/x?user_key={KEY}")] * 2)
    answer = CENClient(KEY, session=session, spacing=0, retries=1).get("/x")
    assert answer.status == 0 and KEY not in answer.error and "user_key=***" in answer.error


def test_status_codes_and_retries():
    session = FakeSession([FakeResponse(429), FakeResponse(403, reason="Forbidden")])
    answer = CENClient(KEY, session=session, spacing=0, retries=2).get("/generacion-real/v3/getDailySum", date="2026-12-21")
    assert answer.status == 403 and "not valid" in answer.error
    assert session.calls[0][1] == {"date": "2026-12-21", "user_key": KEY}


def test_daily_total_reads_a_mapping_or_rows():
    total, parts = daily_total(type("A", (), {"data": {"Solar": 50.0, "Hidráulica": 30.0, "fecha": "2026-12-21"}})())
    assert total == 80.0 and parts == {"Solar": 50.0, "Hidráulica": 30.0}
    rows = [{"tipoTecnologia": "Solar", "valor": 50.0}, {"tipoTecnologia": "Eólica", "valor": 20.5}]
    total, parts = daily_total(type("A", (), {"data": {"data": rows}})())
    assert total == 70.5 and parts["Eólica"] == 20.5
