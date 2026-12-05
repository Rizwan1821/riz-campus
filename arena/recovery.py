"""Local, owner-only snapshots. Use encrypted storage for the live database and backups."""

import argparse
import os
import secrets
import sqlite3
import tempfile
from pathlib import Path

from .store import APP_ID


def copy_db(source, dest, restore=False):
    source, dest = Path(source).resolve(strict=True), Path(dest).absolute()
    if not source.is_file() or dest.exists():
        raise ValueError("Use an existing Arena source and a new destination.")
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "snapshot"
        fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        original = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(stage)
        try:
            if original.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("This is not an Arena database.")
            original.backup(target)
            if (
                target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or target.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Database integrity check failed.")
            if restore:
                with target:
                    target.execute("DELETE FROM sessions")
                    target.execute("DELETE FROM logins")
                    target.execute("DELETE FROM config WHERE key='worker_seen'")
                    target.execute(
                        "UPDATE config SET value=? WHERE key='cookie_key'", (secrets.token_hex(32),)
                    )
                    target.execute(
                        "UPDATE labs SET state='closed',prompt=NULL,evidence=NULL,answer_hash=NULL,reason='recovered offline' WHERE state!='closed'"
                    )
        finally:
            original.close()
            target.close()
        os.link(stage, dest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("backup", "restore"))
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    copy_db(args.source, args.destination, args.operation == "restore")


if __name__ == "__main__":
    main()
