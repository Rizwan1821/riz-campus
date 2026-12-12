"""Narrow local Docker provisioner. No HTTP listener, shell or student-specified commands."""

import argparse
import fcntl
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path

from .store import COURSES, LIMIT, audit, db, enqueue, initialize

HEX = re.compile(r"[0-9a-f]{32}")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
CONTAINER = re.compile(r"[0-9a-f]{64}")


class EngineError(RuntimeError):
    pass


class Engine:
    def __init__(self, image, scope):
        if not IMAGE.fullmatch(image) or not re.fullmatch(r"[a-z0-9]{1,24}", scope):
            raise ValueError(
                "Supply a local sha256 image ID and an alphanumeric installation scope."
            )
        self.image, self.scope = image, scope
        declared = json.loads(
            self.command("image", "inspect", "--format", "{{json .Config.Volumes}}", image)
        )
        if declared:
            raise ValueError("The lab image must declare zero volumes.")

    def command(self, *args):
        try:
            result = subprocess.run(["docker", *args], capture_output=True, timeout=12, check=True)
        except (subprocess.SubprocessError, OSError) as exc:
            raise EngineError("Docker operation unavailable") from exc
        if len(result.stdout) > 262144:
            raise EngineError("Unexpected Docker output size")
        return result.stdout.decode().strip()

    def inventory(self):
        rows = self.command(
            "ps",
            "-a",
            "--no-trunc",
            "--filter",
            "label=org.r1arena.scope=" + self.scope,
            "--format",
            '{{.ID}} {{.Label "org.r1arena.lab"}} {{.Image}}',
        )
        managed = {}
        for line in rows.splitlines():
            fields = line.split(" ", 2)
            if len(fields) != 3 or not CONTAINER.fullmatch(fields[0]) or not HEX.fullmatch(fields[1]):
                raise EngineError("Invalid container inventory in installation scope")
            cid, lab, _ = fields
            if lab in managed:
                raise EngineError("Duplicate lab label in installation scope")
            managed[lab] = cid
        return managed

    def create(self, lab, course):
        if not HEX.fullmatch(lab) or course not in COURSES:
            raise ValueError("Invalid lab definition")
        output = self.command(
            "run",
            "-d",
            "--pull=never",
            "--restart=no",
            "--name",
            "r1arena-" + self.scope + "-" + lab,
            "--label",
            "org.r1arena.scope=" + self.scope,
            "--label",
            "org.r1arena.lab=" + lab,
            "--user",
            "65532:65532",
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges=true",
            "--read-only",
            "--tmpfs",
            "/work:rw,nosuid,nodev,noexec,size=4m,uid=65532,gid=65532,mode=0700",
            "--cpus=0.25",
            "--memory=64m",
            "--memory-swap=64m",
            "--pids-limit=24",
            "--ulimit",
            "nofile=64:64",
            "--ulimit",
            "core=0",
            "--shm-size=1m",
            "--log-driver=none",
            self.image,
            course,
        )
        if not CONTAINER.fullmatch(output):
            raise EngineError("Invalid container ID")
        return output

    def packet(self, cid):
        if not CONTAINER.fullmatch(cid):
            raise ValueError("Invalid container ID")
        if self.command("inspect", "--format", "{{.Image}}", cid) != self.image:
            raise EngineError("Image identity mismatch")
        packet = json.loads(
            self.command(
                "exec", "--user", "65532:65532", cid, "python", "-IB", "/lab/runner.py", "read"
            )
        )
        if (
            not isinstance(packet, dict)
            or set(packet) != {"prompt", "evidence", "answer_hash"}
            or not isinstance(packet["prompt"], str)
            or not 1 <= len(packet["prompt"]) <= 500
            or not isinstance(packet["evidence"], str)
            or not 1 <= len(packet["evidence"]) <= 8192
            or not re.fullmatch(r"[0-9a-f]{64}", packet["answer_hash"])
        ):
            raise ValueError("Invalid evidence packet")
        return packet

    def running(self, cid):
        if not CONTAINER.fullmatch(cid):
            raise ValueError("Invalid container ID")
        return self.command("inspect", "--format", "{{.State.Running}}", cid) == "true"

    def remove(self, cid):
        if not CONTAINER.fullmatch(cid):
            raise ValueError("Invalid container ID")
        self.command("rm", "-f", cid)


def tick(path, engine):
    managed = engine.inventory()
    now = int(time.time())
    with db(path, True) as c:
        c.execute(
            "UPDATE labs SET state='closing',reason='expired' WHERE state IN ('queued','ready') AND expires<=?",
            (now,),
        )
        rows = c.execute(
            "SELECT id,state,course,created FROM labs WHERE state IN ('queued','ready','closing') ORDER BY created,id"
        ).fetchall()
    live = {r["id"] for r in rows}
    # Keep failed removals in the capacity calculation. Retry on the next inventory.
    pending = False

    def discard(key):
        nonlocal pending
        try:
            engine.remove(managed[key])
        except EngineError:
            pending = True
            return False
        del managed[key]
        return True

    for lab in managed.keys() - live:
        discard(lab)
    for row in rows:
        lab, state, course, created = row
        cid = managed.get(lab)
        if state == "closing":
            if cid and not discard(lab):
                continue
            with db(path, True) as c:
                old = c.execute(
                    "SELECT owner,reason FROM labs WHERE id=? AND state='closing'", (lab,)
                ).fetchone()
                c.execute(
                    "UPDATE labs SET state='closed',prompt=NULL,evidence=NULL,answer_hash=NULL WHERE id=? AND state='closing'",
                    (lab,),
                )
                if old and old["reason"] == "reset requested" and course in COURSES:
                    enqueue(c, old["owner"], course)
            continue
        try:
            if not HEX.fullmatch(lab) or course not in COURSES:
                raise ValueError("Invalid definition")
            if state == "ready":
                if not cid or not engine.running(cid):
                    raise ValueError("Lab resource missing")
                continue
            if not cid:
                if len(managed) >= LIMIT:
                    continue
                cid = engine.create(lab, course)
                managed[lab] = cid
            packet = engine.packet(cid)
            with db(path, True) as c:
                changed = c.execute(
                    "UPDATE labs SET state='ready',prompt=?,evidence=?,answer_hash=? WHERE id=? AND state='queued' AND expires>?",
                    (
                        packet["prompt"],
                        packet["evidence"],
                        packet["answer_hash"],
                        lab,
                        int(time.time()),
                    ),
                ).rowcount
                if changed:
                    audit(c, None, "ready", lab)
        except (EngineError, ValueError, TypeError):
            # A container can appear before its private packet is complete. Retry without creating duplicates.
            if int(time.time()) - created >= 30 or state == "ready":
                with db(path, True) as c:
                    c.execute(
                        "UPDATE labs SET state='closing',reason='provisioning failed' WHERE id=? AND state IN ('queued','ready')",
                        (lab,),
                    )
    if pending:
        raise EngineError("Lab cleanup pending")
    with db(path, True) as c:
        c.execute("INSERT OR REPLACE INTO config VALUES('worker_seen',?)", (str(int(time.time())),))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument(
        "--group-state",
        action="store_true",
        help="Allow the private shared service group to write SQLite journals.",
    )
    parser.add_argument(
        "--scope", required=True, help="Unique stable installation name on this Docker daemon"
    )
    args = parser.parse_args()
    os.umask(0o007 if args.group_state else 0o077)
    initialize(args.db)
    with open(str(args.db.resolve()) + ".worker.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        engine = Engine(args.image, args.scope)
        while True:
            try:
                tick(args.db, engine)
            except EngineError:
                logging.error(
                    "Docker reconciliation unavailable. Check daemon connectivity, permissions and installation scope."
                )
            time.sleep(2)


if __name__ == "__main__":
    main()
