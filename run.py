"""R1 Arena operator entry point."""

import argparse
import getpass
import os
import sqlite3
from pathlib import Path
from arena.store import Problem, account, change_password, initialize


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path("private/arena.sqlite3"))
    p.add_argument(
        "--group-state",
        action="store_true",
        help="Allow the private shared service group to write state files.",
    )
    cmds = p.add_subparsers(dest="command", required=True)
    add = cmds.add_parser("account")
    add.add_argument("name")
    add.add_argument("role", choices=("student", "instructor", "admin"))
    cmds.add_parser("password").add_argument("name")
    serve = cmds.add_parser("serve")
    serve.add_argument("--port", type=int, default=8783)
    args = p.parse_args()
    os.umask(0o007 if args.group_state else 0o077)
    initialize(args.db)
    if args.command in ("account", "password"):
        password = getpass.getpass("New password (12–256 characters): ")
        if password != getpass.getpass("Confirm password: "):
            p.error("Passwords differ.")
        try:
            if args.command == "password":
                change_password(args.db, args.name, password)
            else:
                account(args.db, args.name, args.role, password)
        except (Problem, sqlite3.IntegrityError):
            p.error("Invalid or existing account. Check the name and password length.")
    else:
        from waitress import serve
        from arena.web import build

        print(f"R1 Arena at http://127.0.0.1:{args.port}", flush=True)
        serve(
            build(args.db),
            host="127.0.0.1",
            port=args.port,
            threads=4,
            max_request_body_size=8192,
            max_request_header_size=8192,
            channel_timeout=30,
            connection_limit=64,
        )


if __name__ == "__main__":
    main()
