import {
  $,
  el,
  api,
  form,
  field,
  input,
  select,
  encode,
  button,
  section,
  empty,
  notify,
  attempt,
  download,
} from "./client.js";
let activeView = "calendar";
let planned = null;
const kinds = ["Class", "Exam", "Assignment", "Placement", "Notice"];
async function render() {
  const s = await api("state");
  $("role").textContent = s.role;
  const student = s.role.startsWith("student");
  if (!student && activeView === "study") activeView = "calendar";
  const byDay = new Map();
  for (const entry of [
    ...s.events,
    ...(planned?.blocks.map((block) => ({ ...block, kind: "Study", tentative: true })) ?? []),
  ]) {
    const day = entry.start.slice(0, 10);
    if (!byDay.has(day)) byDay.set(day, []);
    byDay.get(day).push(entry);
  }
  const agenda = section(
    "Cohort agenda · India time",
    byDay.size
      ? [...byDay.keys()].sort().map((day) =>
          el("article", { class: "agenda-day" },
            el("h3", {}, new Intl.DateTimeFormat("en-IN", {
              weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
            }).format(new Date(day + "T00:00:00Z"))),
            el("ol", {}, byDay.get(day).sort((a, b) => a.start.localeCompare(b.start)).map((entry) =>
              el("li", { class: entry.tentative ? "tentative" : null },
                el("time", { datetime: entry.start }, entry.start.slice(11, 16)),
                el("div", {}, el("strong", {}, entry.title),
                  el("small", {}, entry.tentative ? "Proposed study · 30 min"
                    : entry.kind + (entry.scope === "cohort" ? " · Cohort" : " · Private backlog"))))),
            )))
      : empty("No scheduled events."),
  );
  const add = el(
    "details",
    { class: "panel" },
    el(
      "summary",
      {},
      student ? "Add a private backlog exam" : "Publish a cohort entry",
    ),
    form(
      "Add to calendar",
      [
        field("Title", input("title", "text", { required: true })),
        student ? null : field("Entry type", select("kind", kinds)),
        field(
          "Start · India time",
          input("start", "datetime-local", { required: true }),
        ),
        field(
          "Minutes",
          input("minutes", "number", { value: 60, min: 5, max: 480 }),
        ),
        student
          ? null
          : field(
              "Class repetitions · weeks",
              input("weeks", "number", { value: 1, min: 1, max: 12 }),
            ),
      ],
      async (b) => {
        await api("event", b);
        planned = null;
        await render();
      },
    ),
  );
  const plan = el("div", { "aria-live": "polite" },
    planned ? el("p", {}, planned.blocks.length + " half-hour blocks placed.") : null,
    planned?.unplaced.map((topic) => el("p", {},
      topic.title + " · " + topic.remaining + " blocks could not fit")));
  const study = student
    ? section(
        "Study plan",
        s.topics.map((t) =>
          el(
            "div",
            { class: "row" },
            el("b", {}, t.title),
            el("p", {}, "Due " + t.due + " · " + t.slots + " half-hour blocks"),
            t.done
              ? el("span", { class: "tag" }, "Completed")
              : button("Mark complete", async () => {
                  await api("complete", { id: t.id });
                  planned = null;
                  await render();
                }),
          ),
        ),
        form(
          "Find free study time",
          [
            field(
              "Plan from",
              input("start", "date", { value: s.today, required: true }),
            ),
          ],
          async (b) => {
            planned = await api("plan", b);
            activeView = "calendar";
            await render();
            $("view-title").focus();
            notify(planned.blocks.length + " proposed study blocks. "
              + planned.unplaced.length + " topics need more time.");
          },
        ),
        plan,
        el(
          "details",
          {},
          el("summary", {}, "Add a syllabus topic"),
          form(
            "Save topic",
            [
              field("Topic", input("title", "text", { required: true })),
              field("Prepare by", input("due", "date", { required: true })),
              field(
                "Half-hour blocks",
                input("slots", "number", { min: 1, max: 40, value: 2 }),
              ),
            ],
            async (b) => {
              await api("topic", b);
              planned = null;
              await render();
            },
          ),
        ),
      )
    : null;
  const assignments = s.events.filter((e) => e.kind === "Assignment");
  const submissions = section(
    "Presentation submissions",
    student && assignments.length
      ? form(
          "Submit presentation",
          [
            field(
              "Assignment",
              select(
                "event",
                assignments.map((e) => [e.id, e.title]),
              ),
            ),
            field(
              "PDF or PPTX · 5 MB",
              input("file", "file", { required: true, accept: ".pdf,.pptx" }),
            ),
          ],
          async (b) => {
            const r = await api("submit", {
              event: b.event,
              name: b.file.name,
              file: await encode(b.file),
            });
            await render();
            notify("Receipt " + r.digest.slice(0, 16));
          },
        )
      : null,
    s.receipts.length
      ? s.receipts.map((r) =>
          el(
            "div",
            { class: "row" },
            button(r.name, async () => {
              const f = await api("fetch", r);
              download(
                f.name,
                Uint8Array.from(atob(f.file), (v) => v.charCodeAt(0)),
                "application/octet-stream",
              );
            }),
            el("p", {}, r.owner + " · " + r.digest.slice(0, 16)),
          ),
        )
      : empty("No submissions yet."),
  );
  const cb = kinds.map((k) =>
    input(k, "checkbox", { checked: s.kinds.includes(k) }),
  );
  const settings = el(
    "details",
    { class: "panel" },
    el("summary", {}, "Calendar export preferences"),
    form(
      "Save selection",
      kinds.map((k, i) => field(k, cb[i])),
      async () => {
        await api("preferences", {
          kinds: kinds.filter((k, i) => cb[i].checked),
        });
        notify("Calendar selection saved.");
      },
    ),
  );
  const views = [
    ["calendar", "Schedule", [agenda, add, settings,
      button("Export my calendar (.ics)", async () =>
        download("my-campus.ics", (await api("ics")).ics, "text/calendar"))]],
    ...(student ? [["study", "Study planner", study]] : []),
    ["submissions", "Submissions", submissions],
  ];
  const [, title, content] = views.find(([key]) => key === activeView);
  $("app").replaceChildren(
    el("nav", { class: "planner-nav", "aria-label": "Planner views" },
      views.map(([key, label]) => {
        const control = button(label, async () => {
          activeView = key;
          await render();
          $("view-title").focus();
        });
        if (key === activeView) control.setAttribute("aria-current", "true");
        return control;
      })),
    el("h2", { id: "view-title", tabindex: "-1" }, title),
    activeView === "calendar" && planned ? plan : null,
    ...[content].flat(),
  );
}
attempt(render);
