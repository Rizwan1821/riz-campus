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

    def choices(rows):
        """The first candidate satisfies the policy. Shuffle all distractors."""
        distractors = rows[1:]
        rng.shuffle(distractors)
        distractors.insert(pick, rows[0])
        return [f"{entry}  {row}" for entry, row in zip(ids, distractors, strict=True)]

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
        prompt = "Escalate a success preceded by two failures for the same account in the prior 60 seconds (inclusive). Return the success event ID."
        first, second = rng.sample(["violet", "ochre", "jade", "indigo"], 2)
        end = rng.randint(90, 240)
        times = rng.sample(range(1, 61), 2)
        events = [
            (end, first, "success"),
            (end - times[0], first, "failed"),
            (end - times[1], first, "failed"),
            (end - 28, second, "failed"),
            (end - 61, second, "failed"),
            (end, second, "success"),
        ]
        other = iter([i for i in ids if i != flag] + [ticket()])
        rows = [
            f"09:{t // 60:02}:{t % 60:02}  {who}  {result}  {flag if k == 0 else next(other)}"
            for k, (t, who, result) in enumerate(events)
        ]
        rng.shuffle(rows)
        lines = ["UTC       ACCOUNT RESULT   EVENT ID"] + rows
    elif slug == "flow":
        threshold = rng.randrange(20, 80) * 1024
        prompt = (
            "Return the ID of the completed outbound TCP flow to destination port 443 "
            f"that sent at least {threshold} bytes. Count only bytes sent by the source."
        )
        rows = [
            f"out TCP 443 complete {threshold + rng.randrange(200)} 200",
            f"in TCP 443 complete {threshold + 400} 300",
            f"out TCP 443 complete {threshold - 1} {threshold + 900}",
            f"out TCP 443 partial {threshold + 20} 120",
            f"out TCP 8443 complete {threshold + 800} 20",
        ]
        lines = ["FLOW ID       DIR PROTO DPORT STATE SENT RECEIVED"] + choices(rows)
    elif slug == "config":
        cap = rng.choice([5, 10, 15, 30])
        prompt = (
            "Settings apply from left to right. Later values override earlier ones. "
            f"Return the service ID with debug off, TLS required and idle timeout 1–{cap} minutes. "
            "Zero disables timeout."
        )
        rows = [
            f"debug=on idle=0 tls=required debug=off idle={cap}",
            f"debug=off tls=required idle={cap} debug=on",
            f"debug=off tls=required idle={cap + 1}",
            f"tls=required debug=off idle={cap} tls=optional",
            f"debug=off idle={cap} tls=required idle=0",
        ]
        lines = ["SERVICE ID    SETTINGS"] + choices(rows)
    elif slug == "binding":
        column = rng.choice(["owner", "team", "region"])
        prompt = (
            f"Return the Python sqlite3 review ID that filters by {column} and active=1, "
            "binding the supplied value as a single parameter. Treat snippets as text."
        )
        query = f"SELECT id FROM reports WHERE {column}=? AND active=1"
        rows = [
            f'db.execute("{query}", (value,))',
            f'db.execute("{query}", ())',
            f'db.execute("{query}", (value, value))',
            f'db.execute("{query.replace("AND", "OR")}", (value,))',
            f'db.execute("{query.replace("active=1", "active=0")}", (value,))',
        ]
        lines = ["REVIEW ID     CODE"] + choices(rows)
    elif slug == "timeline":
        prompt = (
            "Acquisition clocks have different UTC offsets. Return the artifact ID "
            "created first in absolute time. All entries use the same calendar date."
        )
        start = rng.randrange(360, 900)
        offsets = rng.sample([-300, -240, 0, 60, 120, 330], 5)
        elapsed = [0] + rng.sample(range(1, 50), 4)
        rows = []
        for delta, offset in zip(elapsed, offsets):
            local = start + delta + offset
            sign = "-" if offset < 0 else "+"
            rows.append(f"{local // 60:02}:{local % 60:02} {sign}{abs(offset) // 60:02}:{abs(offset) % 60:02}")
        lines = ["ARTIFACT ID   LOCAL UTC_OFFSET"] + choices(rows)
    elif slug == "report":
        who, other = rng.sample(["amber", "steel", "olive", "teal"], 2)
        minute = rng.randrange(10, 58)
        prompt = (
            "Select the incident summary ID that accurately reports the account, UTC time "
            "and outcome of the export. Do not infer the operator or intent."
        )
        rows = [
            f"{who} 11:{minute} denied unknown",
            f"{other} 11:{minute} denied unknown",
            f"{who} 11:{minute + 1} denied unknown",
            f"{who} 11:{minute} succeeded unknown",
            f"{who} 11:{minute} denied malicious",
        ]
        lines = [
            f"11:{minute} UTC  account={who} action=export result=denied",
            f"11:{minute + 1} UTC  account={other} action=view result=succeeded",
            "SUMMARY ID    ACCOUNT UTC OUTCOME INTENT",
        ] + choices(rows)
    else:
        raise ValueError("Unknown exercise")
    return {
        "prompt": prompt,
        "evidence": "\n".join(lines),
        "answer_hash": hashlib.sha256(flag.encode()).hexdigest(),
    }
