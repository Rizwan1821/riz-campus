# Reproduce the verification

Run from the repository root in a Python 3.12 virtual environment. The unit suite uses temporary databases, fresh passwords and a small in-memory worker fixture. This fixture is reachable only from test code. It checks concurrent grading, role and owner boundaries, missing and invalid CSRF tokens, reset, over-quota and expired labs, stale sessions, recovery and Docker argument validation.

```sh
python -m pip install -r requirements.lock coverage==7.18.0
python -m coverage run --branch -m unittest discover -s tests -v
python -m coverage report --include="arena/*,lab/scenario.py" --fail-under=80
```

**Real engine.** Build the image described in the README. Run `python -m scripts.docker_check --image "$image"`. It provisions two lab containers, inspects their settings and kernel status, solves an exercise, resets the other learner, forces expiry in the disposable database and checks that no scope containers remain. The JSON timing includes setup of both labs, validation, reset and cleanup. Image build and fixture account setup are excluded. CI runs this on an Ubuntu Docker host.

**Browser.** Install the test-only dependency with `python -m pip install playwright==1.62.0` and `python -m playwright install chromium`. Run `python -m scripts.browser_check --image "$image"`. This starts a local web server, worker and two disposable accounts, then grades a generated exercise from Chromium. On a machine without Docker, `--fixture` explicitly selects an in-process generator. The committed desktop, mobile and session screenshots were captured from the running portal with this fixture. Use `--output screenshots` to reproduce them. Viewports cover 320, 390 and 1280 pixels.

**Security checks.** CI audits pinned Python runtime packages, blocks high-severity Bandit findings and scans Git history with a checksum-verified Gitleaks binary. Three exact historical fingerprints identify fixed literal answers in the original test fixture. The current test fixture generates its own random answer each run. The exceptions do not apply to other findings, lines or commits. Container base-image CVE coverage and external penetration testing remain outside these checks.

**Grading checks.** The suite in `tests/test_cases.py` derives the answer from each prompt and evidence packet before comparing its digest with the grading key. It samples 40 packets per exercise and checks that each has exactly one solution. SQL snippets are parsed as text using Python's AST. The suite also checks for prerequisite cycles. The screenshots predate the expanded catalogue.
