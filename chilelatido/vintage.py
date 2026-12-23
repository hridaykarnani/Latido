"""Append-only archive of raw API responses ("vintages").

Every pull is written before it is transformed, so any number on the site can be rebuilt
as it was known on a given day. Chile has no public archive of past data vintages (no
ALFRED equivalent), so this archive is the only record of first prints and revisions.
Files are never overwritten or deleted.

Layout: <root>/<source>/<key>/<YYYYMMDDTHHMMSSffffffZ>.json.gz for API responses, and
<stamp>.raw.gz with <stamp>.meta.json beside it for raw pages and files.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

DEFAULT_ROOT = Path("data") / "vintages"
_SAFE = re.compile(r"[^A-Za-z0-9._-]")
_STAMP = "%Y%m%dT%H%M%S%fZ"


class VintageStore:
    def __init__(
        self,
        root: str | Path = DEFAULT_ROOT,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.root = Path(root)
        self._clock = clock

    def __repr__(self) -> str:
        return f"VintageStore({str(self.root)!r})"

    def _dir(self, source: str, key: str) -> Path:
        return self.root / _SAFE.sub("_", source) / _SAFE.sub("_", key)

    def save(self, source: str, key: str, payload, *, params: dict | None = None) -> Path:
        """Write one response. Same-instant saves get a suffix that sorts after the first."""
        retrieved = self._clock()
        directory = self._dir(source, key)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = retrieved.strftime(_STAMP)
        path = directory / f"{stamp}.json.gz"
        counter = 1
        while path.exists():
            path = directory / f"{stamp}_{counter:03d}.json.gz"
            counter += 1
        record = {
            "source": source,
            "key": key,
            "retrieved_at": retrieved.isoformat(),
            "params": params or {},
            "payload": payload,
        }
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False)
        return path

    def save_bytes(self, source: str, key: str, content: bytes, *, meta: dict | None = None) -> Path:
        """Write a raw page or file (gzip) with a JSON record beside it: <stamp>.raw.gz, <stamp>.meta.json."""
        retrieved = self._clock()
        directory = self._dir(source, key)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = retrieved.strftime(_STAMP)
        name = stamp
        counter = 1
        while (directory / f"{name}.raw.gz").exists():
            name = f"{stamp}_{counter:03d}"
            counter += 1
        path = directory / f"{name}.raw.gz"
        with gzip.open(path, "wb") as handle:
            handle.write(content)
        record = {
            "source": source,
            "key": key,
            "retrieved_at": retrieved.isoformat(),
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "meta": meta or {},
        }
        (directory / f"{name}.meta.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    def paths(self, source: str, key: str) -> list[Path]:
        """All snapshots for one series, oldest first."""
        directory = self._dir(source, key)
        if not directory.exists():
            return []
        return sorted(directory.glob("*.json.gz"))

    @staticmethod
    def load(path: str | Path) -> dict:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            return json.load(handle)

    def latest(self, source: str, key: str) -> dict | None:
        paths = self.paths(source, key)
        return self.load(paths[-1]) if paths else None

    def as_of(self, source: str, key: str, when: datetime) -> dict | None:
        """The last snapshot retrieved at or before ``when`` (a timezone-aware datetime)."""
        best = None
        for path in self.paths(source, key):
            record = self.load(path)
            if datetime.fromisoformat(record["retrieved_at"]) <= when:
                best = record
            else:
                break
        return best
