"""Private Arena ledger. All write decisions run inside short immediate transactions."""

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
COURSES = {c["id"]: c for c in json.loads((ROOT / "catalog.json").read_text())}
TTL = 900
LIMIT = 12
APP_ID = 0x52314131
SCHEMA = """
CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','instructor','admin')));
CREATE TABLE IF NOT EXISTS labs (id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users,
    course TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','ready','closing','closed')),
    created INTEGER NOT NULL, expires INTEGER NOT NULL, prompt TEXT, evidence TEXT, answer_hash TEXT,
    tries INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS owner_active ON labs(owner) WHERE state IN ('queued','ready','closing');
CREATE TABLE IF NOT EXISTS completions (owner INTEGER NOT NULL REFERENCES users, course TEXT NOT NULL,
    lab TEXT NOT NULL REFERENCES labs UNIQUE, finished INTEGER NOT NULL, seconds INTEGER NOT NULL, tries INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS completion_owner ON completions(owner,course);
CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS logins (stamp INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, actor INTEGER, action TEXT, lab TEXT);
"""


class Problem(ValueError):
    pass


@contextmanager
def db(path, write=False):
    con = sqlite3.connect(path, isolation_level=None, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield con
        con.commit()
    finally:
        con.close()


def initialize(path):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with db(path, True) as c:
        identity = c.execute("PRAGMA application_id").fetchone()[0]
        tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        original = {"config", "users", "labs", "sessions", "logins", "completions", "audit"}
        if identity not in (0, APP_ID) or (tables and tables != original):
            raise Problem("Choose a separate Arena database. The existing schema is incompatible.")
        if c.execute("PRAGMA user_version").fetchone()[0] > 1:
            raise Problem("This database requires a newer Arena release.")
        for statement in SCHEMA.split(";"):
            if statement.strip():
                c.execute(statement)
        c.execute(f"PRAGMA application_id={APP_ID}")
        c.execute("PRAGMA user_version=1")
        for name in ("cookie_key", "dummy_password"):
            if not c.execute("SELECT 1 FROM config WHERE key=?", (name,)).fetchone():
                value = secrets.token_hex(32)
                if name == "dummy_password":
                    value = generate_password_hash(value)
                c.execute("INSERT INTO config VALUES(?,?)", (name, value))


def account(path, name, role, password):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{2,48}", name) or role not in (
        "admin",
        "instructor",
        "student",
    ):
        raise Problem("Use a valid account name and role.")
    if not 12 <= len(password) <= 256:
        raise Problem("Use a password of 12 to 256 characters.")
    hashed = generate_password_hash(password)
    with db(path, True) as c:
        c.execute("INSERT INTO users(name,password,role) VALUES(?,?,?)", (name, hashed, role))


def change_password(path, name, password):
    if not 12 <= len(password) <= 256:
        raise Problem("Use a password of 12 to 256 characters.")
    hashed = generate_password_hash(password)
    with db(path, True) as c:
        row = c.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()
        if not row:
            raise Problem("Unknown account.")
        c.execute("UPDATE users SET password=? WHERE id=?", (hashed, row["id"]))
        c.execute("DELETE FROM sessions WHERE owner=?", (row["id"],))
        audit(c, row["id"], "operator changed password")


def audit(c, actor, action, lab=None):
    c.execute(
        "INSERT INTO audit(stamp,actor,action,lab) VALUES(?,?,?,?)",
        (int(time.time()), actor, action, lab),
    )


def check_quota(c, owner):
    recent = c.execute(
        "SELECT count(*) FROM labs WHERE owner=? AND created>?", (owner, int(time.time()) - 600)
    ).fetchone()[0]
    if recent >= 12:
        raise Problem("Session limit reached. Try again in ten minutes.")


def enqueue(c, owner, course):
    now = int(time.time())
    key = secrets.token_hex(16)
    c.execute(
        "INSERT INTO labs(id,owner,course,state,created,expires) VALUES(?,?,?,'queued',?,?)",
        (key, owner, course, now, now + TTL),
    )
    audit(c, owner, "queued", key)
    return key


def start(path, owner, course):
    if course not in COURSES:
        raise Problem("Unknown exercise.")
    with db(path, True) as c:
        check_quota(c, owner)
        prerequisite = COURSES[course]["prerequisite"]
        if (
            prerequisite
            and not c.execute(
                "SELECT 1 FROM completions WHERE owner=? AND course=?", (owner, prerequisite)
            ).fetchone()
        ):
            raise Problem("Complete the prerequisite exercise first.")
        if (
            c.execute(
                "SELECT count(*) FROM labs WHERE state IN ('queued','ready','closing')"
            ).fetchone()[0]
            >= LIMIT
        ):
            raise Problem("All lab slots are occupied. Try again once a session closes.")
        if c.execute(
            "SELECT 1 FROM labs WHERE owner=? AND state IN ('queued','ready','closing')", (owner,)
        ).fetchone():
            raise Problem("Close your current lab before starting another.")
        return enqueue(c, owner, course)


def submit(path, owner, lab, answer):
    if not re.fullmatch(r"[a-fA-F0-9]{12}", answer.strip()):
        raise Problem("Enter the 12-character evidence ID shown in the packet.")
    digest = hashlib.sha256(answer.strip().lower().encode()).hexdigest()
    with db(path, True) as c:
        row = c.execute("SELECT * FROM labs WHERE id=? AND owner=?", (lab, owner)).fetchone()
        now = int(time.time())
        if not row or row["state"] != "ready" or row["expires"] <= now:
            raise Problem("This lab is no longer accepting answers.")
        tries = row["tries"] + 1
        correct = hmac.compare_digest(digest, row["answer_hash"])
        reason = "completed" if correct else "attempt limit" if tries >= 3 else ""
        c.execute(
            "UPDATE labs SET tries=?,state=?,reason=? WHERE id=?",
            (tries, "closing" if reason else "ready", reason, lab),
        )
        if correct:
            c.execute(
                "INSERT INTO completions VALUES(?,?,?,?,?,?)",
                (owner, row["course"], lab, now, max(0, now - row["created"]), tries),
            )
        audit(c, owner, reason or "attempt", lab)
        return correct


def close(path, actor, role, lab):
    with db(path, True) as c:
        row = c.execute("SELECT owner,state FROM labs WHERE id=?", (lab,)).fetchone()
        if not row or (row["owner"] != actor and role not in ("admin", "instructor")):
            raise Problem("Lab unavailable.")
        if row["state"] in ("queued", "ready"):
            c.execute(
                "UPDATE labs SET state='closing',reason='closed by operator' WHERE id=?", (lab,)
            )
            audit(c, actor, "close requested", lab)


def reset(path, owner, lab):
    with db(path, True) as c:
        check_quota(c, owner)
        n = c.execute(
            "UPDATE labs SET state='closing',reason='reset requested' WHERE id=? AND owner=? AND state IN ('queued','ready') AND expires>?",
            (lab, owner, int(time.time())),
        ).rowcount
        if not n:
            raise Problem("This session cannot be reset.")
        audit(c, owner, "reset requested", lab)
