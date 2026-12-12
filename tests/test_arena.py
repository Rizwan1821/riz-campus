import concurrent.futures
import hashlib
import json
import re
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from arena import store
from arena.web import build
from arena.worker import Engine, EngineError, tick
from lab.scenario import make


class MemoryEngine:
    """Test fixture only. A web server cannot select this backend."""

    def __init__(self):
        self.flag = secrets.token_hex(6)
        self.live = {}
        self.dead = set()
        self.packet_fails = False

    def inventory(self):
        return dict(self.live)

    def create(self, key, course):
        assert key not in self.live and course in store.COURSES
        self.live[key] = secrets.token_hex(32)
        return self.live[key]

    def running(self, cid):
        return cid not in self.dead

    def packet(self, cid):
        if self.packet_fails:
            raise EngineError("startup")
        return {
            "prompt": "Synthetic fixture",
            "evidence": "fixture evidence",
            "answer_hash": hashlib.sha256(self.flag.encode()).hexdigest(),
        }

    def remove(self, cid):
        del self.live[next(key for key, value in self.live.items() if value == cid)]


class Arena(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "arena.db"
        self.app = build(self.path)
        self.app.testing = True
        self.engine = MemoryEngine()
        store.account(self.path, "learner", "student", secrets.token_urlsafe(24))
        self.password = secrets.token_urlsafe(24)
        store.account(self.path, "analyst", "student", self.password)

    def state(self, key):
        with store.db(self.path) as c:
            return dict(c.execute("SELECT * FROM labs WHERE id=?", (key,)).fetchone())

    def test_catalogue_has_solvable_distinct_packets(self):
        for course in store.COURSES:
            values = [make(course) for _ in range(10)]
            self.assertEqual(len({p["answer_hash"] for p in values}), 10)
            for p in values:
                ids = re.findall(r"\b[0-9a-f]{12}\b", p["evidence"])
                self.assertEqual(
                    sum(
                        hashlib.sha256(i.encode()).hexdigest() == p["answer_hash"] for i in set(ids)
                    ),
                    1,
                )
        self.assertRaises(ValueError, make, "unknown")

    def test_grading_unlocks_path_and_concurrent_repeat_loses(self):
        self.assertRaises(store.Problem, store.start, self.path, 1, "dns")
        key = store.start(self.path, 1, "mode")
        self.assertRaises(store.Problem, store.start, self.path, 1, "mode")
        tick(self.path, self.engine)

        def attempt(_):
            try:
                return store.submit(self.path, 1, key, self.engine.flag.upper())
            except store.Problem:
                return False

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(4))), 1)
        tick(self.path, self.engine)
        self.assertFalse(self.engine.live)
        self.assertIsNone(self.state(key)["evidence"])
        self.assertEqual(self.state(store.start(self.path, 1, "dns"))["state"], "queued")

    def test_attempts_expiry_reset_and_orphan_recovery(self):
        key = store.start(self.path, 1, "hash")
        self.engine.create(key, "hash")  # worker restarted after Docker creation
        orphan = secrets.token_hex(16)
        self.engine.create(orphan, "hash")
        tick(self.path, self.engine)
        self.assertNotIn(orphan, self.engine.live)
        self.assertRaises(store.Problem, store.submit, self.path, 2, key, self.engine.flag)
        self.assertRaises(store.Problem, store.reset, self.path, 2, key)
        self.assertRaises(store.Problem, store.submit, self.path, 1, key, "bad")
        store.reset(self.path, 1, key)
        tick(self.path, self.engine)
        self.assertFalse(self.engine.live)
        with store.db(self.path) as c:
            new = c.execute("SELECT id FROM labs WHERE state='queued'").fetchone()[0]
        self.assertNotEqual(key, new)
        tick(self.path, self.engine)
        for _ in range(3):
            self.assertFalse(store.submit(self.path, 1, new, "000000000000"))
        self.assertRaises(store.Problem, store.submit, self.path, 1, new, self.engine.flag)
        tick(self.path, self.engine)
        self.assertEqual(self.state(new)["reason"], "attempt limit")
        key = store.start(self.path, 1, "mode")
        tick(self.path, self.engine)
        with patch("time.time", return_value=time.time() + 1000):
            self.assertRaises(store.Problem, store.submit, self.path, 1, key, self.engine.flag)
            tick(self.path, self.engine)
        self.assertEqual(self.state(key)["reason"], "expired")
        self.assertFalse(self.engine.live)

    def test_failed_container_and_cleanup_retry(self):
        key = store.start(self.path, 1, "headers")
        self.engine.packet_fails = True
        tick(self.path, self.engine)
        self.assertEqual(self.state(key)["state"], "queued")
        with patch("time.time", return_value=time.time() + 40):
            tick(self.path, self.engine)
        self.assertEqual(self.state(key)["reason"], "provisioning failed")
        with patch.object(self.engine, "remove", side_effect=EngineError("retry")):
            self.assertRaises(EngineError, tick, self.path, self.engine)
        tick(self.path, self.engine)
        self.engine.packet_fails = False
        key = store.start(self.path, 1, "mode")
        tick(self.path, self.engine)
        self.engine.dead.add(self.engine.live[key])
        tick(self.path, self.engine)
        self.assertEqual(self.state(key)["state"], "closing")

    def test_stuck_cleanup_does_not_block_other_learners_or_reset_early(self):
        first = store.start(self.path, 1, "mode")
        tick(self.path, self.engine)
        store.reset(self.path, 1, first)
        second = store.start(self.path, 2, "headers")
        with store.db(self.path, True) as c:
            c.execute("UPDATE labs SET created=created-1 WHERE id=?", (first,))
        with patch.object(self.engine, "remove", side_effect=EngineError("busy")):
            self.assertRaises(EngineError, tick, self.path, self.engine)
        self.assertEqual(self.state(first)["state"], "closing")
        self.assertEqual(self.state(second)["state"], "ready")
        self.assertIn(first, self.engine.live)
        tick(self.path, self.engine)
        self.assertEqual(self.state(first)["state"], "closed")
        self.assertNotIn(first, self.engine.live)
        with store.db(self.path) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM labs WHERE state='queued'").fetchone()[0], 1)

    def test_stuck_orphan_cannot_starve_expired_lab_cleanup(self):
        key = store.start(self.path, 1, "mode")
        tick(self.path, self.engine)
        orphan = self.engine.create(secrets.token_hex(16), "mode")
        remove = self.engine.remove

        def selective(cid):
            if cid == orphan:
                raise EngineError("busy")
            remove(cid)

        with patch.object(self.engine, "remove", side_effect=selective), patch(
            "time.time", return_value=time.time() + 1000
        ):
            self.assertRaises(EngineError, tick, self.path, self.engine)
        self.assertEqual(self.state(key)["state"], "closed")
        self.assertIsNone(self.state(key)["answer_hash"])
        self.assertEqual(list(self.engine.live.values()), [orphan])
        tick(self.path, self.engine)
        self.assertFalse(self.engine.live)

    def test_atomic_capacity_and_validation(self):
        self.assertRaises(store.Problem, store.account, self.path, "space name", "student", "x")
        self.assertRaises(store.Problem, store.account, self.path, "ok", "admin", "short")
        self.assertRaises(store.Problem, store.start, self.path, 1, "outside")
        key = store.start(self.path, 1, "headers")
        self.assertRaises(store.Problem, store.close, self.path, 2, "student", key)
        with patch("arena.store.LIMIT", 1):
            self.assertRaises(store.Problem, store.start, self.path, 2, "mode")
        for _ in range(11):
            store.close(self.path, 1, "student", key)
            tick(self.path, self.engine)
            key = store.start(self.path, 1, "headers")
        self.assertRaises(store.Problem, store.reset, self.path, 1, key)

    def token(self, client):
        with client.session_transaction() as s:
            return s["csrf"]

    def login(self, client, name, pwd):
        client.get("/login")
        return client.post(
            "/login", data={"name": name, "password": pwd, "csrf": self.token(client)}
        )

    def test_web_accounts_csrf_isolation_and_logout(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/").status_code, 302)
        self.assertEqual(client.get("/login", headers={"Host": "elsewhere.test"}).status_code, 400)
        self.assertEqual(client.post("/login", data={}).status_code, 403)
        self.assertEqual(self.login(client, "unknown", "wrong").status_code, 401)
        self.assertEqual(self.login(client, "analyst", self.password).status_code, 302)
        self.assertEqual(client.get("/control").status_code, 403)

        def post(route, **args):
            return client.post(route, data={"csrf": self.token(client), **args})

        self.assertEqual(post("/accounts").status_code, 403)
        self.assertEqual(post("/labs/start", course="dns").status_code, 409)
        self.assertEqual(client.post("/labs/start", data={"course": "mode"}).status_code, 403)
        other = store.start(self.path, 1, "hash")
        self.assertEqual(client.get("/labs/" + other).status_code, 404)
        path = post("/labs/start", course="mode").location
        self.assertIn(b"Provisioning", client.get(path).data)
        tick(self.path, self.engine)
        self.assertIn(b"fixture evidence", client.get(path).data)
        self.assertNotIn(b"answer_hash", client.get(path).data)
        self.assertNotIn(self.engine.packet("x")["answer_hash"].encode(), client.get(path).data)
        self.assertEqual(post(path + "/submit", answer=self.engine.flag).status_code, 302)
        self.assertIn(b"Completed sessions", client.get("/progress").data)
        self.assertEqual(post("/logout").status_code, 302)
        self.assertEqual(client.get("/progress").status_code, 302)

    def test_instructor_admin_roles_and_session_expiry(self):
        store.account(self.path, "teacher", "instructor", self.password)
        store.account(self.path, "operator", "admin", self.password)
        client = self.app.test_client()
        self.login(client, "teacher", self.password)
        self.assertEqual(client.get("/control").status_code, 200)
        key = store.start(self.path, 1, "headers")
        self.assertEqual(
            client.post("/labs/" + key + "/close", data={"csrf": self.token(client)}).status_code,
            302,
        )
        self.assertEqual(
            client.post("/accounts", data={"csrf": self.token(client)}).status_code, 403
        )
        self.login(client, "operator", self.password)
        args = {
            "name": "another",
            "password": self.password,
            "role": "student",
            "csrf": self.token(client),
        }
        self.assertEqual(client.post("/accounts", data=args).status_code, 302)
        self.assertEqual(client.post("/accounts", data=args).status_code, 409)
        with patch("time.time", return_value=time.time() + 9 * 3600):
            self.assertEqual(client.get("/control").status_code, 302)

    def test_login_rate_limit(self):
        with store.db(self.path, True) as c:
            c.executemany("INSERT INTO logins VALUES(?)", [(int(time.time()),)] * 20)
        self.assertEqual(
            self.login(self.app.test_client(), "analyst", self.password).status_code, 429
        )


class DockerContract(unittest.TestCase):
    def test_image_scope_and_fixed_args(self):
        image = "sha256:" + ("1" * 64)
        self.assertRaises(ValueError, Engine, "latest", "alpha")
        self.assertRaises(ValueError, Engine, image, "bad/name")
        cid = "2" * 64
        with patch.object(Engine, "command", return_value="null") as run:
            engine = Engine(image, "alpha")
            run.return_value = '{"unexpected":{}}'
            self.assertRaises(ValueError, Engine, image, "alpha")
            self.assertRaises(ValueError, engine.create, "x", "headers")
            self.assertRaises(ValueError, engine.create, "0" * 32, "other")
            run.return_value = cid
            self.assertEqual(engine.create("0" * 32, "headers"), cid)
            opts = run.call_args.args
            for required in (
                "--pull=never",
                "--read-only",
                "--network=none",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges=true",
                "--pids-limit=24",
                "--memory=64m",
                "--cpus=0.25",
                "65532:65532",
                "--log-driver=none",
            ):
                self.assertIn(required, opts)
            self.assertEqual(opts[-2:], (image, "headers"))
            run.return_value = cid + " " + "a" * 32 + " image"
            self.assertEqual(engine.inventory(), {"a" * 32: cid})
            run.return_value += "\n" + run.return_value
            self.assertRaises(EngineError, engine.inventory)
            for malformed in ("short", cid + " invalid image", "bad " + "a" * 32 + " image"):
                run.return_value = malformed
                self.assertRaises(EngineError, engine.inventory)
            for method in (engine.remove, engine.running, engine.packet):
                self.assertRaises(ValueError, method, "arbitrary")
            run.side_effect = ["unexpected"]
            self.assertRaises(EngineError, engine.packet, cid)
            run.side_effect = [image, "{}"]
            self.assertRaises(ValueError, engine.packet, cid)
            packet = {"prompt": "p", "evidence": "e", "answer_hash": "0" * 64}
            run.side_effect = [image, json.dumps(packet)]
            self.assertEqual(engine.packet(cid), packet)

    def test_daemon_failure_and_unknown_container_do_not_accept_arbitrary_ids(self):
        import subprocess
        image = "sha256:" + "3" * 64
        with patch("arena.worker.subprocess.run") as cli:
            cli.return_value.stdout = b"null"
            engine = Engine(image, "testing")
            cli.side_effect = FileNotFoundError("daemon unavailable")
            self.assertRaises(EngineError, engine.inventory)
            cli.side_effect = subprocess.TimeoutExpired("docker", 12)
            self.assertRaises(EngineError, engine.inventory)
            cli.side_effect = None
            cli.return_value.stdout = b"x" * 262145
            self.assertRaises(EngineError, engine.inventory)
            cli.return_value.stdout = b"unrecognized"
            self.assertRaises(EngineError, engine.create, "a" * 32, "soc")
            cli.return_value.stdout = b"true"
            self.assertTrue(engine.running("b" * 64))
            engine.remove("b" * 64)
            self.assertEqual(cli.call_args.args[0], ["docker", "rm", "-f", "b" * 64])
