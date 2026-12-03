# RIZ Campus

RIZ Campus builds a daily schedule around a cohort timetable and each student's private backlog exams. When a student asks for study time, proposed half-hour blocks appear in the same agenda as published events, with unscheduled work reported above the calendar.

![A student schedule with proposed study blocks from the running planner](screenshots/desktop.png)

## Schedule a topic

Run these commands inside a Python 3.12 virtual environment:

```sh
python -m pip install -r requirements.lock
python run.py --demo --port 8783
```

1. Open the printed **student-a** link and switch to **Study planner**.
2. Choose a start date and select **Find free study time**. The Schedule view places the seeded topic around existing events. Proposed blocks have a dashed marker and stay in the current browser session.
3. Open **student-b** in a separate tab to verify the other student's private exam is absent. In the faculty tab, publish a class or assignment and refresh the relevant student view.

**Submissions** handles PDF and PPTX uploads and shows a content-hash receipt. **Schedule** contains the event editor, export preferences and the ICS download. The export includes stored events selected by type. Study suggestions are a preview until the student schedules them independently.

The server stores one cohort, fixed demo roles and file submissions in local SQLite. Each printed link grants its role. Keep links private and keep the server on loopback. This version has no ERP sync or sign-in service. [Deployment](docs/deployment.md) · [Tests](docs/testing.md) · [Architecture](docs/architecture.md) · [Security](SECURITY.md)
