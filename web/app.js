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
const kinds = ["Class", "Exam", "Assignment", "Placement", "Notice"];
async function render() {
  const s = await api("state");
  $("role").textContent = s.role;
  const student = s.role.startsWith("student"),
    byDay = new Map();
  for (const e of s.events) {
    const d = e.start.slice(0, 10);
    if (!byDay.has(d)) byDay.set(d, []);
    byDay.get(d).push(e);
  }
  const agenda = section(
    "Cohort agenda · India time",
    byDay.size
      ? [...byDay].map(([day, events]) =>
          el(
            "article",
            { class: "day" },
            el("h3", {}, day),
            events.map((e) =>
              el(
                "div",
                { class: "row" },
                el("b", {}, e.start.slice(11) + "  " + e.title),
                el(
                  "p",
                  {},
                  el("span", { class: "tag" }, e.kind),
                  e.scope === "cohort" ? "  Cohort" : "  Private backlog",
                ),
              ),
            ),
          ),
        )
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
        await render();
      },
    ),
  );
  const plan = el("div", {});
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
            const p = await api("plan", b);
            plan.replaceChildren(
              ...p.blocks.map((x) =>
                el("p", {}, x.start.replace("T", " ") + " · " + x.title),
              ),
              ...p.unplaced.map((x) =>
                empty(x.title + " · " + x.remaining + " blocks could not fit"),
              ),
              !p.blocks.length && !p.unplaced.length
                ? empty("No pending topics.")
                : el("span", {}),
            );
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
  $("app").replaceChildren(
    el(
      "nav",
      {},
      button("Export my calendar (.ics)", async () =>
        download("my-campus.ics", (await api("ics")).ics, "text/calendar"),
      ),
    ),
    el(
      "div",
      { class: "grid" },
      el("div", {}, agenda, add),
      el("div", {}, study, submissions, settings),
    ),
  );
}
attempt(render);
