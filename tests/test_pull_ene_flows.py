"""Offline tests for scripts/pull_ine_ene_flows.py: which pairs are reused, which are computed, and files without the
needed columns. Every database here is synthetic; the network is replaced by fakes."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    spec = importlib.util.spec_from_file_location("pull_ine_ene_flows", ROOT / "scripts" / "pull_ine_ene_flows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def database(shift: int) -> bytes:
    """Synthetic: 20 employed and 5 unemployed people; ``shift`` of the unemployed find work in the next file."""
    lines = ["idrph;edad;activ;fact_cal;sexo"]
    lines += [f"e{k};30;1;1;{1 + k % 2}" for k in range(20)]
    lines += [f"u{k};30;{1 if k < shift else 2};1;{1 + k % 2}" for k in range(5)]
    return ("\n".join(lines) + "\n").encode()


class FakeResponse:
    def __init__(self, data: bytes):
        self.status_code, self.data = 200, data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        for start in range(0, len(self.data), 16):  # small chunks, as a slow server might send
            yield self.data[start:start + 16]


class FakeSession:
    def __init__(self, contents):
        self.contents, self.calls = contents, []

    def get(self, url, **kwargs):
        self.calls.append(url)
        return FakeResponse(self.contents[url])


def test_download_skips_files_without_the_columns():
    module = load_script()
    session = FakeSession({"a": b"idrph;edad;activ;fact_cal\n1;30;1;1\n", "b": b"id;edad;activ;fact_cal\n1;30;1;1\n"})
    # The fake sends 16-byte chunks, so the header arrives in pieces.
    assert module.download(session, "a") == session.contents["a"] and module.download(session, "b") is None


def test_pairs_are_reused_when_their_files_are_unchanged(tmp_path, monkeypatch):
    module = load_script()
    files = {(2026, m): f"https://www.ine.gob.cl/f{m}.csv" for m in (2, 3, 5, 6, 8, 9)}
    contents = {url: database(shift=m % 3) for (_, m), url in files.items()}
    session = FakeSession(contents)
    monkeypatch.setattr(module, "OUT", tmp_path / "ene_flows.csv")
    monkeypatch.setattr(module, "STATE", tmp_path / "ene_flows_source.json")
    monkeypatch.setattr(module, "csv_files", lambda s, years=8: files)
    monkeypatch.setattr(module, "check_url", lambda url: url)
    monkeypatch.setattr(module.requests, "Session", lambda: session)
    assert module.main([]) == 0
    first = pd.read_csv(tmp_path / "ene_flows.csv")
    # Pairs: February to May and May to August (calendar quarters) and June to September (the latest); five files.
    assert list(first["month"]) == ["2026-06-01", "2026-09-01", "2026-10-01"] and len(session.calls) == 5
    # A new month: only the new pair's two files are downloaded; the other rows are kept.
    files[(2026, 10)] = "https://www.ine.gob.cl/f10.csv"
    files[(2026, 7)] = "https://www.ine.gob.cl/f7.csv"
    contents.update({files[(2026, 10)]: database(shift=1), files[(2026, 7)]: database(shift=2)})
    session.calls.clear()
    assert module.main([]) == 0
    second = pd.read_csv(tmp_path / "ene_flows.csv")
    assert list(second["month"]) == ["2026-06-01", "2026-09-01", "2026-11-01"]
    assert sorted(session.calls) == sorted([files[(2026, 7)], files[(2026, 10)]])
    assert second.iloc[0].equals(first.iloc[0])
    state = json.loads((tmp_path / "ene_flows_source.json").read_text())
    assert "2026-06" not in state["files"] and "2026-10" in state["files"]  # the old latest pair's files are dropped


def test_unusable_files_are_remembered(tmp_path, monkeypatch):
    module = load_script()
    files = {(2026, m): f"https://www.ine.gob.cl/f{m}.csv" for m in (2, 5, 6, 8, 9)}
    contents = {url: database(shift=1) for url in files.values()}
    contents[files[(2026, 2)]] = b"id;edad;activ;fact_cal\n1;30;1;1\n"  # synthetic: no idrph column
    session = FakeSession(contents)
    monkeypatch.setattr(module, "OUT", tmp_path / "ene_flows.csv")
    monkeypatch.setattr(module, "STATE", tmp_path / "ene_flows_source.json")
    monkeypatch.setattr(module, "csv_files", lambda s, years=8: files)
    monkeypatch.setattr(module, "check_url", lambda url: url)
    monkeypatch.setattr(module.requests, "Session", lambda: session)
    assert module.main([]) == 0
    assert list(pd.read_csv(tmp_path / "ene_flows.csv")["month"]) == ["2026-09-01", "2026-10-01"]
    state = json.loads((tmp_path / "ene_flows_source.json").read_text())
    assert state["unusable"] == {"2026-02": files[(2026, 2)]}
    session.calls.clear()
    assert module.main([]) == 0 and session.calls == []  # nothing new: nothing downloaded
