"""Tests for scripts/check_no_secrets.py. All tokens here are synthetic, made up for the tests."""

import gzip
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_no_secrets.py"
spec = importlib.util.spec_from_file_location("check_no_secrets", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

TOKEN = "synthetic-token/42+x"  # not a real token


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "vintages" / "bde").mkdir(parents=True)
    (tmp_path / "vintages" / "bde" / "clean.json.gz").write_bytes(gzip.compress(b'{"Codigo": 0}'))
    (tmp_path / "registry.csv").write_text("seriesId,spanishTitle\nF073,Dolar observado\n")
    return tmp_path


@pytest.fixture
def env(monkeypatch):
    for var in check.TOKEN_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("BCCHAPI_TOKEN", TOKEN)


def test_clean_tree_passes(tree, env, capsys):
    assert check.main([str(tree)]) == 0
    assert "Clean" in capsys.readouterr().out


def test_token_inside_gzip_is_found(tree, env, capsys):
    leak = tree / "vintages" / "bde" / "leak.json.gz"
    leak.write_bytes(gzip.compress(f'{{"url": "?token={TOKEN}"}}'.encode()))
    assert check.main([str(tree)]) == 1
    out = capsys.readouterr().out
    assert "leak.json.gz" in out
    assert TOKEN not in out


def test_url_encoded_token_is_found(tree, env):
    (tree / "log.txt").write_text("GET ...?token=synthetic-token%2F42%2Bx&function=GetSeries")
    assert check.main([str(tree)]) == 1


def test_missing_paths_are_skipped(tree, env):
    assert check.main([str(tree / "nope"), str(tree / "registry.csv")]) == 0


def test_no_token_in_environment_checks_nothing(tree, monkeypatch):
    for var in check.TOKEN_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    (tree / "log.txt").write_text(TOKEN)
    assert check.main([str(tree)]) == 0
