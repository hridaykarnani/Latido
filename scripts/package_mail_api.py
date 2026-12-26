"""Package the reader API (chilelatido/mail/readers.py) for its Lambda function, aws/latido-mail.yaml.

Usage:  python scripts/package_mail_api.py --out readers.zip
        python scripts/package_mail_api.py --settings     (for the workflow: ready, role, region, function, api)

The zip holds readers.py, registry/mail_lists.csv as mail_lists.csv and an index.py that hands the function's events
to readers.handler (the template's placeholder code is index.handler too). The files get a fixed date, so the same code
makes the same zip. The mail-api workflow uploads it with the GitHub role and checks the API answers.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.mail.send import load_settings

INDEX = '"""Lambda entry point: chilelatido/mail/readers.py, packaged as readers.py."""\n\nfrom readers import handler  # noqa: F401\n'
STAMP = (2026, 12, 26, 0, 0, 0)


def build(out: Path) -> list[str]:
    files = {
        "index.py": INDEX.encode("utf-8"),
        "readers.py": (ROOT / "chilelatido" / "mail" / "readers.py").read_bytes(),
        "mail_lists.csv": (ROOT / "registry" / "mail_lists.csv").read_bytes(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=STAMP)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return list(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="readers.zip")
    parser.add_argument("--settings", action="store_true", help="print the settings the workflow needs and stop")
    args = parser.parse_args(argv)
    if args.settings:
        s = load_settings()
        print(f"ready={'true' if s.ready else 'false'}")
        print(f"role={s.role}")
        print(f"region={s.region}")
        print(f"function={s.function}")
        print(f"api={s.api}")
        return 0
    names = build(Path(args.out))
    print(f"Wrote {args.out}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
