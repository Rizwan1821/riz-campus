"""Self-contained Linux Docker integration test with disposable learners and an isolated scope."""

import argparse
import json
import re
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from arena import store
from arena.worker import Engine, tick


def snapshot(path, key):
    with store.db(path) as c:
        return dict(c.execute("SELECT * FROM labs WHERE id=?", (key,)).fetchone())


def ready(path, engine, key):
    for _ in range(35):
        tick(path, engine)
        row = snapshot(path, key)
        if row["state"] == "ready":
            return row
        time.sleep(0.3)
    raise RuntimeError("Lab did not become ready")


def verify_limits(engine, cid):
    record = json.loads(engine.command("inspect", cid))[0]
    host = record["HostConfig"]
    assert record["Image"] == engine.image and record["Config"]["User"] == "65532:65532"
    assert not host["Privileged"] and host["ReadonlyRootfs"] and "ALL" in host["CapDrop"]
    assert host["NetworkMode"] == "none" and not host["PortBindings"]
    assert not host["Binds"] and not host["Devices"] and not host["VolumesFrom"]
    assert not record["Mounts"] or all(m["Type"] == "tmpfs" for m in record["Mounts"])
    assert (
        host["PidMode"] != "host"
        and host["IpcMode"] != "host"
        and host["RestartPolicy"]["Name"] == "no"
    )
    assert host["NanoCpus"] == 250000000 and host["PidsLimit"] == 24
    assert host["Memory"] == host["MemorySwap"] == 64 * 1024**2
    assert set(host["Tmpfs"]) == {"/work"} and set(host["Tmpfs"]["/work"].split(",")) >= {
        "noexec",
        "nosuid",
        "nodev",
        "size=4m",
    }
    assert any("no-new-privileges" in entry for entry in host["SecurityOpt"])
    assert host["LogConfig"]["Type"] == "none"
    # Read kernel-reported identity and sandbox status without initiating network connections.
    status = engine.command("exec", cid, "cat", "/proc/self/status")
    assert re.search(r"^Seccomp:\s+2$", status, re.M)
    assert re.search(r"^CapEff:\s+0+$", status, re.M)
    assert re.search(r"^NoNewPrivs:\s+1$", status, re.M)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--image", required=True)
    engine = Engine(args.parse_args().image, "ci" + secrets.token_hex(6))
    with TemporaryDirectory() as root:
        path = Path(root) / "arena.db"
        store.initialize(path)
        for name in ("learner1", "learner2"):
            store.account(path, name, "student", secrets.token_urlsafe(24))
        try:
            began = time.monotonic()
            first = store.start(path, 1, "mode")
            second = store.start(path, 2, "hash")
            packet = ready(path, engine, first)
            ready(path, engine, second)
            resources = engine.inventory()
            assert len(resources) == 2 and len(set(resources.values())) == 2
            for cid in resources.values():
                verify_limits(engine, cid)
            flag = next(
                line.split()[-1]
                for line in packet["evidence"].splitlines()
                if line.startswith("-rw-------  report")
            )
            assert store.submit(path, 1, first, flag)
            store.reset(path, 2, second)
            tick(path, engine)
            assert not engine.inventory()
            with store.db(path) as c:
                replacement = c.execute(
                    "SELECT id FROM labs WHERE state='queued' AND owner=2"
                ).fetchone()[0]
            ready(path, engine, replacement)
            assert replacement != second and snapshot(path, second)["evidence"] is None
            with store.db(path, True) as c:
                c.execute("UPDATE labs SET expires=0 WHERE id=?", (replacement,))
            tick(path, engine)
            assert not engine.inventory() and snapshot(path, replacement)["reason"] == "expired"
            print(
                json.dumps(
                    dict(
                        simultaneous_labs=2,
                        inspected_containers=2,
                        accepted_completions=1,
                        resets=1,
                        expired=1,
                        remaining_containers=0,
                        elapsed_seconds=round(time.monotonic() - began, 3),
                    )
                )
            )
        finally:
            for cid in engine.inventory().values():
                engine.remove(cid)


if __name__ == "__main__":
    main()
