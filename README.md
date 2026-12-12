# R1 Arena
**Practice. Investigate. Defend.**

R1 Arena is a self-hosted defensive training range for Linux. Each learner opens a private, short-lived container, examines a randomized synthetic evidence packet and submits its matching evidence ID. Three learning paths cover eleven exercises. The application records completions, elapsed time and attempts. Instructors can close sessions and review class outcomes. Administrators can also create accounts.

## Run a private range

Use Python 3.12, a Linux Docker Engine with cgroup CPU, memory and PID limiting, and two local processes. Set up a virtual environment and run the following from the repository root.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.lock
python run.py account operator admin
python run.py account learner student
python run.py serve
```

Both account commands prompt for a new password. The web portal listens only on 127.0.0.1. Open **http://127.0.0.1:8783**. In another terminal with the same environment activated, build the bundled image and start the worker.

```sh
docker build -t r1-arena-lab:local lab
image=$(docker image inspect --format '{{.Id}}' r1-arena-lab:local)
python -m arena.worker --db private/arena.sqlite3 --image "$image" --scope arena1
```

Choose a unique, stable scope per installation on a Docker daemon. The worker accepts only a local immutable image ID. Configure separate OS service accounts for a permanent installation. Give Docker access only to the worker. [Deployment and recovery](docs/deployment.md)

## Try one investigation

1. Sign in as the learner and open **The private export** under Systems. The worker provisions the evidence and the queue page refreshes automatically.
2. Find the row owned by `report` with permissions `-rw-------`. Submit its 12-character file ID. **My progress** records the result and unlocks the DNS exercise.
3. Start a new lab, select **Reset lab** and reopen the replacement from the practice range. The worker removes the old container and generates fresh evidence. A session expires after 15 minutes. Three incorrect IDs end the attempt.
4. Sign in as an instructor or administrator and open **Control room** to see results from actual completed sessions.

![R1 Arena practice range with synthetic training exercises](screenshots/desktop.png)

The exercises use synthetic data for file and DNS review, traffic analysis, service configuration, web headers, SQLite parameter binding, approval policy, evidence hashing, forensic timelines, sign-in triage and incident reporting. These exercises provide guided investigations. The learner interface offers no shell, target URL, code upload or arbitrary Docker options. The web application and lab containers receive no Docker socket. Containers have no external network or published ports.

## Verify and learn

```sh
python -m unittest discover -s tests -v
python -m scripts.docker_check --image "$image"
```

The second command uses a disposable database and a unique Docker scope. It checks two concurrent labs, isolation settings, kernel restrictions, grading, reset, expiry and cleanup. [Architecture](docs/architecture.md) · [Testing](docs/testing.md) · [Learning guide](LEARNING.md) · [Security](SECURITY.md)

The original RIZ Campus application is recoverable on branch `archive/riz-campus` and tag `riz-campus-archive-v1` at `064d37d`. Its private databases have a separate schema. R1 Arena uses a fresh database. The project has no runtime links to other portfolio applications. MIT licensed. [Licence](LICENSE)
