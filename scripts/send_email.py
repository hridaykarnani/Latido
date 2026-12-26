"""Send an issue of a Latido email through Amazon SES (chilelatido/mail/send.py).

Usage:  python scripts/send_email.py [--issue emails/semana/2026-12-26] --mode dry|test|all [--force]
        python scripts/send_email.py --settings     (for the workflow: ready, role, region, as GITHUB_OUTPUT lines)

--issue defaults to the newest issue under emails/semana. ``dry`` counts the readers who would get it, ``test`` sends
only to testers, ``all`` to every confirmed reader, which registry/mail.json must allow (``sending``). AWS credentials
come from the environment: in GitHub Actions, the role in registry/mail.json through GitHub's OIDC token. After an
``all`` run the issue's meta.json and sent.json record it (the workflow commits them). Prints counts, never addresses.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chilelatido.mail.readers import Store
from chilelatido.mail.send import SendRefused, load_settings, record, send_issue


def santiago_today():
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Santiago")).date()
    except Exception:  # noqa: BLE001 - no time-zone database: Chile's summer offset
        return (datetime.now(UTC) - timedelta(hours=3)).date()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--issue", help="an issue folder (default: the newest under emails/semana)")
    parser.add_argument("--mode", choices=["dry", "test", "all"], default="dry")
    parser.add_argument("--force", action="store_true", help="send again to readers who already got it")
    parser.add_argument("--settings", action="store_true", help="print the settings the workflow needs and stop")
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.settings:
        print(f"ready={'true' if settings.ready else 'false'}")
        print(f"role={settings.role}")
        print(f"region={settings.region}")
        print(f"sending={'true' if settings.sending else 'false'}")
        return 0

    folder = Path(args.issue) if args.issue else max((ROOT / "emails" / "semana").glob("*/meta.json"),
                                                     default=None, key=lambda p: p.parent.name)
    if folder is None:
        print("No issue to send.")
        return 1
    folder = folder.parent if folder.name == "meta.json" else folder
    if not (folder / "meta.json").exists():
        print(f"No issue in {folder}.")
        return 1

    import boto3

    store = Store(settings.table, resource=boto3.resource("dynamodb", region_name=settings.region))
    ses = boto3.client("sesv2", region_name=settings.region)
    try:
        result = send_issue(folder, args.mode, store, ses, settings, today=santiago_today(), force=args.force)
    except SendRefused as err:
        print(f"Not sent: {err}")
        return 1
    summary = result.summary()
    print(json.dumps(summary, indent=2))
    if args.mode == "all" and result.sent and not result.stopped:
        record(folder, result, datetime.now(UTC).isoformat(timespec="seconds"))
    return 1 if result.stopped or (result.failed and not result.sent) else 0


if __name__ == "__main__":
    sys.exit(main())
