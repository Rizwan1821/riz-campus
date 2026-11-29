# RIZ Campus

A cohort calendar combines class meetings, placements, notices and assignments with each student’s private backlog exams. The planner allocates half-hour syllabus blocks around those events and explicitly reports work that cannot fit before its deadline.

![RIZ Campus running locally with demonstration data](screenshots/desktop.png)

## Try the demo

Install Python 3.12. Open a terminal in this repository. These PowerShell commands also work in the VS Code terminal.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe run.py --demo --port 8783
```

Open the complete local link printed in the terminal. It includes a temporary role credential. The demonstration data stays in a separate folder from personal records.

1. Open student-a. Select **Find free study time** to place the demo syllabus topic around classes and the private exam.
2. Open the faculty link and publish a class, assignment or notice. Classes can repeat weekly. Refresh the student view.
3. Submit a PDF or PPTX for an assignment and retain its content-hash receipt. Faculty can download the submitted bytes. Export a student’s selected event types as a calendar file.

## Personal setup

Use `python run.py --port 8783` for a private local instance. Four launch links represent two synthetic students, faculty and a department operator. Class and exam entry times use India Standard Time. Imported calendar files contain UTC events readable in common calendar software.

## Implementation and scope

SQLite scopes events to the cohort or a single student. The planner sorts unfinished topics by deadline and scans a fourteen-day horizon, reserving free thirty-minute intervals between 07:00 and 20:00. A proposed slot cannot overlap a visible event or a previously allocated slot. Presentations are stored as opaque attachments with a SHA-256 receipt. A replacement submission becomes the current version.

This release supports one cohort and four fixed roles. It does not sync with a college ERP. Calendar export preferences select event types; importing the result into a calendar is manual. Push reminders, real authentication, submission-version retention and interactive offline editing are future work. No private academic records are included.

## Verification

Run the following command inside the virtual environment.

```sh
python -m unittest discover -s tests -v
```

A two-slot plan avoids both a shared class and a private backlog exam, while the second student sees only cohort events.

[Linux setup, backup and recovery](docs/deployment.md) · [Security model](SECURITY.md) · [Verification](docs/testing.md) · [Mobile screenshot](screenshots/mobile.png)

Released under the MIT license. Implementation and documentation were developed with AI assistance.
