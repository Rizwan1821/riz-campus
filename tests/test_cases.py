"""Solve the visible packet without using the generator's answer key."""
import ast
import hashlib
import re
import unittest
from datetime import datetime

from arena.store import COURSES
from lab.scenario import make


def solve(course, prompt, evidence):
    lines = evidence.splitlines()
    rows = [line.split() for line in lines[1:]]
    if course == "mode":
        return [i for m, user, i in rows if m == "-rw-------" and user == "report"]
    if course == "dns":
        alias = lines[0].split()[-1]
        address, = [r[2] for r in rows if r[0] == alias]
        return [r[1] for r in rows if r[0] == address]
    if course == "headers":
        return [r.split()[0] for r in lines
                if r.split(maxsplit=1)[1] == "Content-Security-Policy: frame-ancestors 'none'"]
    if course == "access":
        return [i for i, role, action, result in rows
                if action == "approve" and role != "reviewer" and result == "granted"]
    if course == "hash":
        return [i for i, digest in rows[3:] if digest == lines[1]]
    if course == "soc":
        prior = {}
        matches = []
        for stamp, user, outcome, i in sorted(rows):
            now = datetime.strptime(stamp, "%H:%M:%S")
            if outcome == "failed":
                prior.setdefault(user, []).append(now)
            elif sum(0 < (now - t).total_seconds() <= 60 for t in prior.get(user, [])) >= 2:
                matches.append(i)
        return matches
    if course == "flow":
        threshold = int(re.search(r"(\d+) bytes", prompt)[1])
        return [i for i, direction, proto, port, state, sent, _ in rows
                if (direction, proto, port, state) == ("out", "TCP", "443", "complete")
                and int(sent) >= threshold]
    if course == "config":
        limit = int(re.search(r"(\d+) minutes", prompt)[1])
        matches = []
        for i, *settings in rows:
            config = dict(item.split("=") for item in settings)
            if config["debug"] == "off" and config["tls"] == "required" and 0 < int(config["idle"]) <= limit:
                matches.append(i)
        return matches
    if course == "binding":
        field = prompt.split("filters by ")[1].split()[0]
        matches = []
        for row in lines[1:]:
            i, source = row.split(maxsplit=1)
            call = ast.parse(source, mode="eval").body
            query, args = call.args
            if (ast.unparse(call.func) == "db.execute"
                    and query.value.endswith(f"WHERE {field}=? AND active=1")
                    and ast.unparse(args) == "(value,)"):
                matches.append(i)
        return matches
    if course == "timeline":
        stamps = [(datetime.strptime(t + offset, "%H:%M%z"), i) for i, t, offset in rows]
        earliest = min(t for t, i in stamps)
        return [i for t, i in stamps if t == earliest]
    if course == "report":
        event, = [r.split() for r in lines if "action=export" in r]
        return [i for i, user, stamp, outcome, intent in rows[2:]
                if (user, stamp, outcome, intent) == (
                    event[2].split("=")[1], event[0], event[4].split("=")[1], "unknown"
                )]
    raise AssertionError(f"Missing solver for {course}")


class EvidenceTests(unittest.TestCase):
    def test_unique_solution_from_visible_evidence(self):
        for course in COURSES:
            with self.subTest(course=course):
                for _ in range(40):
                    packet = make(course)
                    self.assertLessEqual(len(packet["prompt"]), 500)
                    self.assertLessEqual(len(packet["evidence"]), 8192)
                    ids = solve(course, packet["prompt"], packet["evidence"])
                    self.assertEqual(len(ids), 1)
                    self.assertRegex(ids[0], r"^[0-9a-f]{12}$")
                    self.assertEqual(hashlib.sha256(ids[0].encode()).hexdigest(), packet["answer_hash"])

    def test_prerequisites_resolve_to_foundation_in_the_same_path(self):
        for course, info in COURSES.items():
            seen = {course}
            while info["prerequisite"]:
                parent = info["prerequisite"]
                self.assertNotIn(parent, seen)
                self.assertEqual(COURSES[parent]["path"], info["path"])
                seen.add(parent)
                info = COURSES[parent]
            self.assertEqual(info["level"], "Foundation")
