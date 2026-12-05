"""Generate a fresh, fictional evidence packet inside a private lab."""

import hashlib
import secrets


def ticket():
    return secrets.token_hex(6)


def make(slug):
    rng = secrets.SystemRandom()
    ids = [ticket() for _ in range(5)]
    pick = rng.randrange(5)
    flag = ids[pick]
    if slug == "mode":
        prompt = "Return the file ID for the report-owned regular file with permissions 0600."
        lines = ["MODE        OWNER    FILE ID"]
        others = iter(
            [
                ("-rw-r-----", "report"),
                ("-rw-------", "backup"),
                ("-r--------", "report"),
                ("-rw-rw----", "report"),
            ]
        )
        for idx, entry in enumerate(ids):
            mode, owner = ("-rw-------", "report") if idx == pick else next(others)
            lines.append(f"{mode}  {owner:8} {entry}")
    elif slug == "dns":
        prompt = "Resolve upload.lab.test using the supplied zone. Return the inventory ID for its IPv4 destination."
        addresses = rng.sample(range(1, 250), 5)
        lines = ["upload.lab.test. CNAME node-" + str(pick) + ".lab.test."]
        lines += [f"node-{i}.lab.test. A 192.0.2.{n}" for i, n in enumerate(addresses)]
        lines += ["Inventory"] + [f"192.0.2.{n}  {i}" for n, i in zip(addresses, ids)]
    elif slug == "headers":
        prompt = "Policy requires an enforced CSP frame-ancestors 'none' directive. Return the response ID that meets it."
        policies = iter(
            [
                "Content-Security-Policy-Report-Only: frame-ancestors 'none'",
                "Content-Security-Policy: default-src 'none'",
                "X-Frame-Options: SAMEORIGIN",
                "Content-Security-Policy: frame-ancestors 'self'",
            ]
        )
        lines = [
            i
            + "   "
            + ("Content-Security-Policy: frame-ancestors 'none'" if k == pick else next(policies))
            for k, i in enumerate(ids)
        ]
    elif slug == "access":
        prompt = "Only a reviewer may approve a release. Return the request ID for an approval granted against policy."
        others = iter(
            [
                "reviewer approve granted",
                "reader view granted",
                "reader approve denied",
                "reviewer view granted",
            ]
        )
        lines = ["REQUEST ID    ROLE ACTION DECISION"]
        lines += [
            i + "  " + ("reader approve granted" if k == pick else next(others))
            for k, i in enumerate(ids)
        ]
    elif slug == "hash":
        prompt = "Return the copy ID whose SHA-256 digest matches the trusted acquisition record."
        hashes = [hashlib.sha256(secrets.token_bytes(48)).hexdigest() for _ in ids]
        lines = ["Trusted acquisition", hashes[pick], "", "Copy catalogue"]
        lines += [f"{i}  {h}" for i, h in zip(ids, hashes)]
    elif slug == "soc":
        prompt = "Escalate a success preceded by two failures for the same account in the prior 60 seconds. Return the success event ID."
        events = [("09:00:50", "violet", "success", flag)]
        other = iter(i for k, i in enumerate(ids) if k != pick)
        for when, who, result in [
            ("09:00:01", "violet", "failed"),
            ("09:00:11", "ochre", "failed"),
            ("09:00:46", "violet", "failed"),
            ("09:01:04", "ochre", "success"),
        ]:
            events.append((when, who, result, next(other)))
        rng.shuffle(events)
        lines = ["UTC       ACCOUNT RESULT   EVENT ID"] + ["  ".join(e) for e in events]
    else:
        raise ValueError("Unknown exercise")
    return {
        "prompt": prompt,
        "evidence": "\n".join(lines),
        "answer_hash": hashlib.sha256(flag.encode()).hexdigest(),
    }
