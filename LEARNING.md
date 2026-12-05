# Understand one Arena session

Start the portal and worker using the README. Launch **The private export**, solve it once and open your progress. Follow that single session through these files.

| Source | What to trace |
| --- | --- |
| `arena/web.py` | Login reserves an attempt before scrypt verification. The browser receives a signed cookie. A hash of the random session token references a server-side account. Route guards check roles, owner IDs and CSRF. |
| `arena/store.py` | `start` checks course prerequisites and quotas before `enqueue`. A partial unique index covers the three active states. Find the transaction in `submit` that binds an accepted flag to exactly one completion. |
| `arena/worker.py` | `tick` compares the ledger with the installation's labeled Docker containers. Trace how it handles an interruption after container creation and a reset requested before the packet is ready. |
| `lab/scenario.py` and `lab/runner.py` | Each generator builds a case and a new answer. The container writes its packet by renaming a private temporary file. The web form receives the prompt and evidence only. |
| `arena/recovery.py` | The live database is copied with SQLite backup. Follow which records survive restore and which security state is invalidated. |

## Debug the lifecycle

Open a second terminal. Use the instructor control room to observe who owns a queued lab. If the worker heartbeat is absent, check its database path and Docker permissions. For a stuck lab, compare `docker ps -a --filter label=org.r1arena.scope=arena1` with the live row. Query harmless counts using the SQLite CLI, for example `SELECT state,count(*) FROM labs GROUP BY state;`. Avoid copying signed cookies, answer digests or passwords into logs. The web process still rejects expired answers while the worker is stopped.

## Explain your design

- **Why can two simultaneous correct answers produce only one completion?** The immediate SQLite write transaction serializes both checks. The first changes the state to closing. The second no longer sees a ready lab. The completion table also has a unique lab constraint.
- **What happens to an expired lab if Docker is unavailable?** The portal refuses new grades. The lab process has its own lifetime. When the worker gets access again, it removes the container and clears the stored packet.
- **Why store an image ID and use fixed command arguments?** Students cannot select an executable or supply Docker options. A reviewed local image and a bounded course ID determine the container behavior.
- **What grows with the class?** Reconciliation time is proportional to visible containers plus active sessions. Path completion lookup uses the owner/course index. History and audit storage grow with attempts and completions. The active capacity is independent of total history.

## Implementation exercises

1. Add a new synthetic evidence generator and its catalogue entry. Test that the packet contains exactly one matching answer and that its ID changes across attempts.
2. Add a personal progress export with a test showing one learner cannot read another learner's records.
3. Time provisioning and solve time separately. Use the two timestamps to explain which part of an apparent slowdown comes from Docker.
