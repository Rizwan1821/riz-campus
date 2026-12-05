import sqlite3
import tempfile
import unittest
from pathlib import Path
from arena.recovery import copy_db
from arena.store import Problem, db, initialize
from test_arena import MemoryEngine
from arena import store
from arena.worker import tick
import secrets


class Recovery(unittest.TestCase):
    def test_restored_progress_survives_and_sessions_and_live_packets_do_not(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, backup, target = [root / name for name in ("live", "backup", "restored")]
            initialize(source)
            store.account(source, "student", "student", secrets.token_urlsafe(24))
            engine = MemoryEngine()
            key = store.start(source, 1, "hash")
            tick(source, engine)
            self.assertTrue(store.submit(source, 1, key, engine.flag))
            tick(source, engine)
            new = store.start(source, 1, "soc")
            tick(source, engine)
            with db(source, True) as c:
                c.execute("INSERT INTO sessions VALUES('fixture digest',1,12345)")
                old = c.execute("SELECT value FROM config WHERE key='cookie_key'").fetchone()[0]
            copy_db(source, backup)
            self.assertRaises(ValueError, copy_db, source, backup)
            copy_db(backup, target, True)
            initialize(target)
            with db(target) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM completions").fetchone()[0], 1)
                self.assertFalse(c.execute("SELECT * FROM sessions").fetchall())
                self.assertNotEqual(
                    old, c.execute("SELECT value FROM config WHERE key='cookie_key'").fetchone()[0]
                )
                self.assertEqual(
                    tuple(
                        c.execute("SELECT state,evidence FROM labs WHERE id=?", (new,)).fetchone()
                    ),
                    ("closed", None),
                )
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_refuses_unrelated_database_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "legacy.sqlite3"
            c = sqlite3.connect(path)
            c.execute("CREATE TABLE cohort(name)")
            c.close()
            self.assertRaises(Problem, initialize, path)
            self.assertRaises(ValueError, copy_db, path, path.with_suffix(".copy"))
            with db(path) as c:
                self.assertEqual(
                    [r[0] for r in c.execute("SELECT name FROM sqlite_master")], ["cohort"]
                )

    def test_operator_password_change_revokes_browser_session(self):
        from arena.web import build

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "auth"
            app = build(path)
            client = app.test_client()
            password = secrets.token_urlsafe(20)
            store.account(path, "learner", "student", password)
            client.get("/login")
            with client.session_transaction() as s:
                csrf = s["csrf"]
            client.post("/login", data=dict(csrf=csrf, name="learner", password=password))
            self.assertEqual(client.get("/progress").status_code, 200)
            store.change_password(path, "learner", secrets.token_urlsafe(24))
            self.assertEqual(client.get("/progress").status_code, 302)
            self.assertRaises(Problem, store.change_password, path, "absent", password)
            self.assertRaises(Problem, store.change_password, path, "learner", "bad")

    def test_password_reset_during_hash_check_cannot_issue_stale_session(self):
        from arena.web import build
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "race"
            app = build(path)
            password = secrets.token_urlsafe(24)
            store.account(path, "learner", "student", password)
            client = app.test_client()
            client.get("/login")
            with client.session_transaction() as s:
                csrf = s["csrf"]

            def change_during_check(*args):
                store.change_password(path, "learner", secrets.token_urlsafe(24))
                return True

            with patch("arena.web.check_password_hash", side_effect=change_during_check):
                res = client.post("/login", data=dict(csrf=csrf, name="learner", password=password))
            self.assertEqual(res.status_code, 401)
            self.assertEqual(client.get("/progress").status_code, 302)
