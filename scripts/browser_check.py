"""Exercise the actual browser interface with disposable accounts and synthetic evidence."""

import argparse
import secrets
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server
from arena import store
from arena.web import build
from arena.worker import Engine, tick
from lab.scenario import make


class Fixture:
    """Explicit in-process fixture for screenshots on a host without Docker."""

    def __init__(self):
        self.live, self.packets = {}, {}

    def inventory(self):
        return dict(self.live)

    def create(self, lab, course):
        self.live[lab] = lab
        self.packets[lab] = make(course)
        return lab

    def packet(self, cid):
        return self.packets[cid]

    def remove(self, cid):
        del self.live[cid]
        del self.packets[cid]

    def running(self, cid):
        return cid in self.live


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fixture", action="store_true")
    mode.add_argument("--image")
    p.add_argument("--output", type=Path)
    p.add_argument("--chromium")
    args = p.parse_args()
    engine = Fixture() if args.fixture else Engine(args.image, "browser" + secrets.token_hex(6))
    if args.output:
        args.output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as temp:
        path = Path(temp) / "browser.sqlite3"
        app = build(path)
        pwd = secrets.token_urlsafe(24)
        store.account(path, "practice-student", "student", pwd)
        store.account(path, "practice-instructor", "instructor", pwd)
        tick(path, engine)
        stop = threading.Event()
        failures = []

        def process():
            while not stop.wait(0.3):
                try:
                    tick(path, engine)
                except Exception as err:
                    failures.append(type(err).__name__)
                    return

        worker = threading.Thread(target=process)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        host = threading.Thread(target=server.serve_forever)
        worker.start()
        host.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=args.chromium)
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                page.on("pageerror", lambda e: failures.append(str(e)))

                def signin(name):
                    page.goto(f"http://127.0.0.1:{server.server_port}/login")
                    page.get_by_label("Account name").fill(name)
                    page.get_by_label("Password").fill(pwd)
                    page.get_by_role("button", name="Sign in").click()
                    expect(page.get_by_role("heading", name="Practice range")).to_be_visible()

                signin("practice-student")
                for width, filename in ((1280, "desktop"), (390, "mobile"), (320, None)):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if filename and args.output:
                        page.screenshot(path=args.output / (filename + ".png"), full_page=True)
                page.get_by_role("article").filter(has_text="The private export").get_by_role(
                    "button"
                ).click()
                evidence = page.locator("pre")
                expect(evidence).to_be_visible(timeout=60000)
                flag = next(
                    row.split()[-1]
                    for row in evidence.inner_text().splitlines()
                    if row.startswith("-rw-------  report")
                )
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if args.output:
                    page.set_viewport_size({"width": 1280, "height": 900})
                    page.screenshot(path=args.output / "session.png", full_page=True)
                page.get_by_label("Evidence ID").fill(flag)
                page.get_by_role("button", name="Validate answer").click()
                page.get_by_role("link", name="My progress").click()
                expect(page.get_by_role("cell", name="The private export")).to_be_visible()
                page.get_by_role("button", name="Sign out").click()
                signin("practice-instructor")
                page.get_by_role("link", name="Control room").click()
                expect(page.get_by_role("cell", name="The private export")).to_be_visible()
                assert not failures, failures
                print(
                    "Sign-in, three viewport widths, launch, grading, progress, sign-out and instructor analytics passed on Chromium",
                    browser.version,
                )
                browser.close()
        finally:
            stop.set()
            worker.join()
            server.shutdown()
            host.join()
            server.server_close()
            for cid in engine.inventory().values():
                engine.remove(cid)


if __name__ == "__main__":
    main()
