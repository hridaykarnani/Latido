"""The repository's indexes stay complete: every house measure is listed in measures/README.md and every script in
scripts/README.md, and each measure folder has its three files."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_measure_is_indexed_and_complete():
    index = (ROOT / "measures" / "README.md").read_text(encoding="utf-8")
    folders = sorted(p for p in (ROOT / "measures").iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))
    assert folders
    for folder in folders:
        assert f"[`{folder.name}`]({folder.name}/)" in index, folder.name
        for name in ("build.py", "check.json", "README.md"):
            assert (folder / name).exists(), f"{folder.name}/{name}"
        config = json.loads((folder / "check.json").read_text(encoding="utf-8"))
        assert config["measures"] and config["page"] and config["title_es"] and config["title_en"]
    assert f"{len(folders)} folders" in index


def test_every_script_is_indexed():
    index = (ROOT / "scripts" / "README.md").read_text(encoding="utf-8")
    for script in sorted((ROOT / "scripts").glob("*.py")):
        assert f"`{script.name}`" in index, script.name
