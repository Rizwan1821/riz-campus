# Architecture

The Flask portal serves HTML through Waitress on loopback. SQLite serializes admission, answer validation and completion with immediate transactions. The Docker worker is a separate Linux CLI. The portal has no provisioning endpoint and the worker has no network listener. Accounts, sessions and progress belong exclusively to this installation. The academic planner database is rejected.

| Boundary | Accepted input | Result |
| --- | --- | --- |
| Browser → portal | Signed session cookie, per-session CSRF token and bounded form fields | Role and ownership checked in the portal. The result page excludes the stored answer digest. |
| Portal → ledger | Course from the six bundled definitions and authenticated account ID | One active lab per learner, 12 active labs per installation and at most 12 new sessions per learner in ten minutes. |
| Worker → Docker | Fixed image ID, configured installation scope, validated random lab ID and allowlisted course | Detached non-root container. Commands use fixed argument arrays. No uploaded definitions, published ports or host mounts. |
| Worker → portal | Bounded prompt, evidence and answer digest | The portal presents an escaped evidence packet. The worker records a heartbeat after successful reconciliation. |

## Lifecycle

A start request commits a queued row. The worker finds containers by installation scope and lab ID. It reuses a container left by an interrupted start. The fixture generator picks new evidence and an answer inside that container. Once the packet is available the worker conditionally promotes the row to ready. If the learner closed it during provisioning, cleanup wins.

A correct flag inserts one completion and moves the lab to closing in the same transaction. A wrong answer consumes one of three attempts. Elapsed time uses creation to completion, including provisioning. The web process independently enforces expiry when grading. A reset removes the original container before atomically closing that row and queueing a new ID. Closing and expiry clear the packet. A failed removal is retried. Labels allow the worker to remove orphaned containers after a restart. The lab process exits after 900 seconds even if the worker is offline. Metadata cleanup resumes with the worker.

## Ownership and data

A student can view and grade only their own packets. Instructors and administrators see active session ownership and aggregate measured outcomes. Both can request closure. Only an administrator can create accounts through the browser. The local owner can create an account or reset a password using the CLI. Password reset revokes that account's sessions. The audit table records actions and timestamps, excluding submitted answers and passwords. A local database administrator can edit records. Back up to a protected destination and apply local retention rules.

## Operating limits

One host, one database and one worker per installation. The worker locks its database-specific lock file. Reconciliation polls every two seconds, examining at most 12 active rows under ordinary admission. Completion history and audit records grow with use. Review storage regularly. Container initialization, cleanup and browser refresh add latency. Suspended host clocks or Docker outages can delay cleanup.
