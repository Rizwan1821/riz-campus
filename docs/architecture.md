# Architecture

SQLite scopes events to the cohort or a single student. The planner sorts unfinished topics by deadline and scans a fourteen-day horizon, reserving free thirty-minute intervals between 07:00 and 20:00. A proposed slot cannot overlap a visible event or a previously allocated slot. Presentations are stored as opaque attachments with a SHA-256 receipt. A replacement submission becomes the current version.

## Request path

The browser sends JSON to the loopback server. The server checks the session and routes the operation to the domain module in run.py. SQLite transactions persist state in the private data directory. External executables, if used, are selected by application code.

## Engineering trade-off

This release supports one cohort and four fixed roles. It does not sync with a college ERP. Calendar export preferences select event types; importing the result into a calendar is manual. Push reminders, real authentication, submission-version retention and interactive offline editing are future work. No private academic records are included.

## Operator interaction

The browser separates Schedule, Study planner and Submissions. The planner response is merged into the day timeline as a temporary overlay. Topic or event edits in the same session invalidate that overlay. Calendar export reads the stored events.
