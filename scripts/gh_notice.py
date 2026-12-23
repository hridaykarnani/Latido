"""Print a text file as GitHub Actions notice annotations, split into chunks.

Usage:  python scripts/gh_notice.py TITLE FILE [--level notice|error]
Annotations can be read back through the API, which is how a session without access to
the source hosts reads the inspect task's output. At most 9 chunks of 50,000 characters.
"""

import sys

CHUNK = 50_000


def escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main() -> int:
    title, path = sys.argv[1], sys.argv[2]
    level = sys.argv[4] if len(sys.argv) > 4 and sys.argv[3] == "--level" else "notice"
    text = open(path, encoding="utf-8", errors="replace").read()
    chunks = [text[i : i + CHUNK] for i in range(0, len(text), CHUNK)][:9] or [""]
    for number, chunk in enumerate(chunks, 1):
        label = title if len(chunks) == 1 else f"{title} ({number}/{len(chunks)})"
        print(f"::{level} title={escape(label)}::{escape(chunk)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
