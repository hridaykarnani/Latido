"""Fail if the BDE token appears in any file that is about to be published.

Usage:  python scripts/check_no_secrets.py PATH [PATH ...]
Reads the token from BCCHAPI_TOKEN and searches every file under the given paths, gzip files
included, for the token as written and as URL-encoded. Prints only the paths of files that
contain it, never the token. Paths that do not exist are skipped.

The GitHub workflow runs this before it uploads raw responses or commits generated files,
because GitHub hides secrets in logs but not in artifacts or commits.

Exit codes: 0 clean (or no token in the environment), 1 token found.
"""

from __future__ import annotations

import gzip
import os
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chilelatido.bde import TOKEN_ENV_VARS  # noqa: E402

GZIP_MAGIC = b"\x1f\x8b"


def read_bytes(path: Path) -> bytes:
    """Return a file's bytes, decompressed if it is gzip."""
    data = path.read_bytes()
    if data[:2] == GZIP_MAGIC:
        try:
            return gzip.decompress(data)
        except (OSError, EOFError):
            return data
    return data


def files_under(paths: Iterable[str | Path]) -> Iterator[Path]:
    for path in map(Path, paths):
        if path.is_file():
            yield path
        elif path.is_dir():
            yield from (f for f in sorted(path.rglob("*")) if f.is_file())


def find_token(paths: Iterable[str | Path], token: str) -> list[Path]:
    """Files under ``paths`` that contain the token, as written or URL-encoded."""
    needles = {token.encode(), quote(token, safe="").encode()}
    return [f for f in files_under(paths) if any(n in read_bytes(f) for n in needles)]


def main(argv: list[str] | None = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    # Same lookup as chilelatido.bde.get_token, which strips stray whitespace.
    token = next(
        (os.environ[v].strip() for v in TOKEN_ENV_VARS if os.environ.get(v, "").strip()), ""
    )
    # The CEN key travels in URLs too: check for it the same way when the run has it.
    secrets = [s for s in (token, os.environ.get("CEN_SIP_KEY", "").strip()) if s]
    if not secrets:
        print("No token in the environment; nothing to check.")
        return 0
    hits = sorted({path for secret in secrets for path in find_token(paths, secret)})
    for path in hits:
        print(f"Token found in {path}")
    if hits:
        return 1
    print(f"Clean: no token in {sum(1 for _ in files_under(paths))} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
