"""Cohort calendar, personal exam planning and assignment receipts."""

import base64
import hashlib
import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, time, timedelta, timezone

from localapp import (
    choice,
    database,
    decode_file,
    iso_day,
    require,
    serve,
    text,
    timestamp,
)

IST = timezone(timedelta(hours=5, minutes=30))
KINDS = ("Class", "Exam", "Assignment", "Placement", "Notice")
STAFF = ("faculty", "department")
STUDENTS = ("student-a", "student-b")


def local_time(value):
    moment = datetime.fromisoformat(text(value, "Date and time", 19))
    if moment.tzinfo is not None or moment.second:
        raise ValueError("Use a local date and minute in India.")
    return moment


def calendar_text(value):
    return (
        value.replace("\\", "\\\\")
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def fold(line):
    parts, current = [], ""
    for char in line:
        if len((current + char).encode()) > 75:
            parts.append(current)
            current = " "
        current += char
    return "\r\n".join(parts + [current])


def ical(events):
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//RIZ Campus//Academic Desk//EN",
        "CALSCALE:GREGORIAN",
    ]
    for item in events:
        start = local_time(item["start"]).replace(tzinfo=IST).astimezone(timezone.utc)
        fmt = "%Y%m%dT%H%M%SZ"
        lines.extend(
            [
                "BEGIN:VEVENT",
                "UID:" + item["id"] + "@riz-campus.local",
                "DTSTAMP:" + datetime.now(timezone.utc).strftime(fmt),
                "DTSTART:" + start.strftime(fmt),
                "DTEND:" + (start + timedelta(minutes=item["minutes"])).strftime(fmt),
                "SUMMARY:" + calendar_text(item["title"]),
                "CATEGORIES:" + item["kind"],
                "END:VEVENT",
            ]
        )
    return "\r\n".join(map(fold, lines + ["END:VCALENDAR"])) + "\r\n"


def validate_slides(name, raw):
    if name.lower().endswith(".pdf") and raw.startswith(b"%PDF-"):
        # Treat files as opaque attachments. Check the final cross-reference pointer.
        match = re.search(rb"startxref\s+(\d{1,12})\s+%%EOF\s*$", raw[-1500:])
        if match:
            offset = int(match[1])
            if offset < len(raw) and (
                raw[offset : offset + 4] == b"xref"
                or re.match(rb"\d+\s+\d+\s+obj\b", raw[offset : offset + 100])
            ):
                return
    if name.lower().endswith(".pptx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                files = archive.infolist()
                names = set(archive.namelist())
                if (
                    len(files) <= 1600
                    and sum(f.file_size for f in files) <= 40_000_000
                    and {"[Content_Types].xml", "ppt/presentation.xml"} <= names
                    and not any(n.lower().endswith("vbaproject.bin") for n in names)
                ):
                    info = archive.getinfo("ppt/presentation.xml")
                    if info.file_size <= 500_000:
                        markup = archive.read(info)
                        if (
                            b"<!DOCTYPE" not in markup.upper()
                            and ET.fromstring(markup).tag.rsplit("}", 1)[-1]
                            == "presentation"
                        ):
                            return
        except (zipfile.BadZipFile, ET.ParseError, RuntimeError, NotImplementedError):
            pass
    raise ValueError("Choose a PDF or PPTX within the file limits.")


class Campus:
    roles = (*STUDENTS, *STAFF)

    def __init__(self, folder, args):
        self.path = folder / "campus.sqlite"
        with database(self.path) as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS event(id TEXT PRIMARY KEY,scope TEXT,kind TEXT,title TEXT,start TEXT,minutes INTEGER);
            CREATE TABLE IF NOT EXISTS topic(id TEXT PRIMARY KEY,owner TEXT,title TEXT,due TEXT,slots INTEGER,done INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS submission(event TEXT REFERENCES event(id),owner TEXT,name TEXT,blob BLOB,digest TEXT,at TEXT,PRIMARY KEY(event,owner));
            CREATE TABLE IF NOT EXISTS pref(owner TEXT PRIMARY KEY,kinds TEXT);
            CREATE TABLE IF NOT EXISTS seeded(id INTEGER PRIMARY KEY);""")
            if args.demo and not db.execute("SELECT 1 FROM seeded").fetchone():
                today = datetime.now(IST).date()
                for kind, title, offset, hour, mins, scope in [
                    ("Class", "Computer networks lab", 0, 10, 90, "cohort"),
                    ("Assignment", "Seminar presentation", 1, 16, 30, "cohort"),
                    ("Exam", "Signals backlog exam", 2, 10, 120, "student-a"),
                    ("Placement", "Placement practice round", 3, 14, 60, "cohort"),
                    ("Notice", "Department briefing", 1, 9, 20, "cohort"),
                ]:
                    start = datetime.combine(
                        today + timedelta(days=offset), time(hour)
                    ).isoformat(timespec="minutes")
                    db.execute(
                        "INSERT INTO event VALUES(?,?,?,?,?,?)",
                        (uuid.uuid4().hex, scope, kind, title, start, mins),
                    )
                db.execute(
                    "INSERT INTO topic VALUES(?,?,?,?,?,0)",
                    (
                        uuid.uuid4().hex,
                        "student-a",
                        "Sampling theorem",
                        (today + timedelta(days=2)).isoformat(),
                        3,
                    ),
                )
                db.execute("INSERT INTO seeded VALUES(1)")

    def events(self, db, actor):
        return [
            dict(r)
            for r in db.execute(
                "SELECT * FROM event WHERE scope='cohort' OR scope=? ORDER BY start,id",
                (actor,),
            )
        ]

    def plan(self, db, actor, start):
        events = self.events(db, actor)
        busy = []
        for event in events:
            begin = local_time(event["start"])
            busy.append((begin, begin + timedelta(minutes=event["minutes"])))
        topics = list(
            db.execute(
                "SELECT * FROM topic WHERE owner=? AND done=0 ORDER BY due,id", (actor,)
            )
        )
        result = []
        unplaced = []
        now = datetime.now(IST).replace(tzinfo=None)
        for topic in topics:
            remaining = topic["slots"]
            for day in range(14):
                current = start + timedelta(days=day)
                if current.isoformat() > topic["due"] or not remaining:
                    break
                for half in range(26):
                    begin = datetime.combine(current, time(7)) + timedelta(
                        minutes=30 * half
                    )
                    end = begin + timedelta(minutes=30)
                    if begin < now or any(begin < hi and lo < end for lo, hi in busy):
                        continue
                    busy.append((begin, end))
                    result.append(
                        {
                            "title": topic["title"],
                            "start": begin.isoformat(timespec="minutes"),
                        }
                    )
                    remaining -= 1
                    if not remaining:
                        break
            if remaining:
                unplaced.append({"title": topic["title"], "remaining": remaining})
        return {"blocks": result, "unplaced": unplaced}

    def action(self, actor, op, b):
        with database(self.path) as db:
            events = self.events(db, actor)
            if op in ("state", "ics"):
                pref = db.execute(
                    "SELECT kinds FROM pref WHERE owner=?", (actor,)
                ).fetchone()
                kinds = (
                    pref[0].split(",")
                    if pref and pref[0]
                    else ([] if pref else list(KINDS))
                )
                if op == "ics":
                    return {"ics": ical([e for e in events if e["kind"] in kinds])}
                receipts = [
                    dict(r)
                    for r in db.execute(
                        "SELECT event,owner,name,digest,at FROM submission WHERE owner=? OR ? IN ('faculty','department') ORDER BY at DESC",
                        (actor, actor),
                    )
                ]
                topics = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM topic WHERE owner=? ORDER BY due,id", (actor,)
                    )
                ]
                return {
                    "role": actor,
                    "events": events,
                    "topics": topics,
                    "receipts": receipts,
                    "kinds": kinds,
                    "today": datetime.now(IST).date().isoformat(),
                }
            if op == "event":
                private = actor in STUDENTS
                kind = "Exam" if private else choice(b["kind"], KINDS)
                title = text(b["title"], "Event", 140)
                start = local_time(b["start"])
                mins = int(b["minutes"])
                weeks = 1 if private or kind != "Class" else int(b.get("weeks", 1))
                if not (1 <= weeks <= 12 and 5 <= mins <= 480):
                    raise ValueError("Use 5–480 minutes and 1–12 weeks.")
                scope = actor if private else "cohort"
                for week in range(weeks):
                    day = (start + timedelta(weeks=week)).isoformat(timespec="minutes")
                    db.execute(
                        "INSERT INTO event VALUES(?,?,?,?,?,?)",
                        (uuid.uuid4().hex, scope, kind, title, day, mins),
                    )
            elif op == "topic":
                require(actor, *STUDENTS)
                n = int(b["slots"])
                if not 1 <= n <= 40:
                    raise ValueError("Choose 1–40 study blocks.")
                db.execute(
                    "INSERT INTO topic VALUES(?,?,?,?,?,0)",
                    (
                        uuid.uuid4().hex,
                        actor,
                        text(b["title"], "Topic", 120),
                        iso_day(b["due"]),
                        n,
                    ),
                )
            elif op == "complete":
                require(actor, *STUDENTS)
                if not db.execute(
                    "UPDATE topic SET done=1 WHERE id=? AND owner=?", (b["id"], actor)
                ).rowcount:
                    raise ValueError("Topic unavailable.")
            elif op == "plan":
                require(actor, *STUDENTS)
                return self.plan(db, actor, date.fromisoformat(iso_day(b["start"])))
            elif op == "preferences":
                kinds = b["kinds"]
                if not isinstance(kinds, list) or any(k not in KINDS for k in kinds):
                    raise ValueError("Invalid calendar selection.")
                db.execute(
                    "INSERT OR REPLACE INTO pref VALUES(?,?)",
                    (actor, ",".join(sorted(set(kinds)))),
                )
            elif op == "submit":
                require(actor, *STUDENTS)
                if not any(
                    e["id"] == b["event"] and e["kind"] == "Assignment" for e in events
                ):
                    raise ValueError("Select a cohort assignment.")
                raw = decode_file(b["file"])
                name = text(b["name"], "Filename", 120)
                validate_slides(name, raw)
                digest = hashlib.sha256(raw).hexdigest()
                db.execute(
                    "INSERT OR REPLACE INTO submission VALUES(?,?,?,?,?,?)",
                    (b["event"], actor, name, raw, digest, timestamp()),
                )
                return {"digest": digest}
            elif op == "fetch":
                owner = b["owner"] if actor in STAFF else actor
                row = db.execute(
                    "SELECT name,blob FROM submission WHERE event=? AND owner=?",
                    (b["event"], owner),
                ).fetchone()
                if not row:
                    raise ValueError("Submission unavailable.")
                return {"name": row[0], "file": base64.b64encode(row[1]).decode()}
            else:
                raise ValueError("Unknown operation.")
            return {"ok": True}


if __name__ == "__main__":
    serve(Campus, "riz-campus")
