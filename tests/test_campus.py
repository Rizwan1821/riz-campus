import base64
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from run import Campus, ical


class CampusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.act = Campus(Path(tmp.name), SimpleNamespace(demo=False)).action
        self.day = (date.today() + timedelta(days=4)).isoformat()

    def test_personal_plan_uses_free_time_only(self):
        for role, title in (("faculty", "Lab"), ("student-a", "Backlog")):
            self.act(
                role,
                "event",
                dict(
                    kind="Class",
                    title=title,
                    start=self.day + ("T07:00" if role == "faculty" else "T08:00"),
                    minutes=60,
                ),
            )
        self.act("student-a", "topic", dict(title="Unit 1", due=self.day, slots=2))
        blocks = self.act("student-a", "plan", {"start": self.day})["blocks"]
        self.assertEqual([x["start"][-5:] for x in blocks], ["09:00", "09:30"])
        self.assertEqual(len(self.act("student-b", "state", {})["events"]), 1)
        self.assertFalse(self.act("student-b", "state", {})["topics"])

    def test_receipts_visibility_and_calendar(self):
        self.act(
            "faculty",
            "event",
            dict(
                kind="Assignment",
                title="Seminar, A",
                start=self.day + "T10:00",
                minutes=30,
            ),
        )
        e = self.act("student-a", "state", {})["events"][0]
        pdf = b"%PDF-1.4\nxref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1>>\nstartxref\n9\n%%EOF\n"
        f = dict(event=e["id"], name="slides.pdf", file=base64.b64encode(pdf).decode())
        self.assertEqual(len(self.act("student-a", "submit", f)["digest"]), 64)
        self.assertFalse(self.act("student-b", "state", {})["receipts"])
        with self.assertRaises(ValueError):
            self.act("student-b", "fetch", {"event": e["id"], "owner": "student-a"})
        self.assertEqual(
            self.act("faculty", "fetch", {"event": e["id"], "owner": "student-a"})[
                "file"
            ],
            f["file"],
        )
        self.assertIn("T043000Z", ical([e]))
        self.assertIn("Seminar\\, A", ical([e]))
        with self.assertRaises(ValueError):
            self.act(
                "student-a",
                "submit",
                f | {"file": base64.b64encode(b"%PDF-truncated").decode()},
            )
        self.act("student-a", "preferences", {"kinds": []})
        self.assertNotIn("BEGIN:VEVENT", self.act("student-a", "ics", {})["ics"])
