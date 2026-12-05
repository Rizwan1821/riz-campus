"""Loopback training portal. The process only handles SQLite and HTTP."""

import hashlib
import hmac
import secrets
import sqlite3
import time
from functools import wraps
from datetime import datetime, timezone

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .store import (
    COURSES,
    ROOT,
    Problem,
    account,
    audit,
    close,
    db,
    initialize,
    reset,
    start,
    submit,
)


def build(path):
    initialize(path)
    app = Flask(
        __name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static")
    )
    with db(path) as c:
        settings = dict(c.execute("SELECT key,value FROM config"))
    app.config.update(
        SECRET_KEY=settings["cookie_key"],
        TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
        MAX_CONTENT_LENGTH=8192,
        SESSION_COOKIE_NAME="r1_arena",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_FORM_PARTS=12,
    )

    app.add_template_filter(
        lambda stamp: datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d %H:%M"), "utc"
    )

    @app.before_request
    def envelope():
        # Accessing host invokes Flask's trusted-host validation before any state change.
        if request.host.split(":")[0] not in (
            "localhost",
            "127.0.0.1",
        ) and not request.host.startswith("[::1]"):
            abort(400)
        g.user = None
        session.setdefault("csrf", secrets.token_urlsafe(24))
        raw = session.get("auth")
        now = int(time.time())
        if raw:
            with db(path) as c:
                g.user = c.execute(
                    "SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.owner WHERE s.digest=? AND s.expires>?",
                    (hashlib.sha256(raw.encode()).hexdigest(), now),
                ).fetchone()
        if request.method == "POST" and not hmac.compare_digest(
            session["csrf"].encode(), request.form.get("csrf", "").encode()
        ):
            abort(403)

    @app.after_request
    def headers(resp):
        resp.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            }
        )
        return resp

    def role(*allowed):
        def guard(fn):
            @wraps(fn)
            def verify(*args, **kwargs):
                if not g.user:
                    return redirect(url_for("login"))
                if allowed and g.user["role"] not in allowed:
                    abort(403)
                return fn(*args, **kwargs)

            return verify

        return guard

    @app.errorhandler(Problem)
    def problem(err):
        return render_template("error.html", message=str(err)), 409

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(429)
    def problem_http(err):
        if err.code == 400:
            return "Invalid request.", 400
        labels = {
            400: "Invalid request.",
            403: "This action is unavailable. Reload the page to refresh your session.",
            404: "Page or lab unavailable.",
            413: "Request exceeds the size limit.",
            429: "Sign-in limit reached. Try again in five minutes.",
        }
        return render_template("error.html", message=labels[err.code]), err.code

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html")
        name, password = request.form.get("name", ""), request.form.get("password", "")
        now = int(time.time())
        with db(path, True) as c:
            c.execute("DELETE FROM logins WHERE stamp<=?", (now - 300,))
            if c.execute("SELECT count(*) FROM logins").fetchone()[0] >= 20:
                abort(429)
            c.execute("INSERT INTO logins VALUES(?)", (now,))
            user = c.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
        if (
            not check_password_hash(
                user["password"] if user else settings["dummy_password"], password
            )
            or not user
        ):
            return render_template(
                "login.html", error="Account name or password is incorrect."
            ), 401
        token = secrets.token_urlsafe(32)
        with db(path, True) as c:
            current = c.execute("SELECT password FROM users WHERE id=?", (user["id"],)).fetchone()
            if not current or not hmac.compare_digest(user["password"], current[0]):
                return render_template(
                    "login.html", error="Account credentials changed. Sign in again."
                ), 401
            c.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            if session.get("auth"):
                c.execute(
                    "DELETE FROM sessions WHERE digest=?",
                    (hashlib.sha256(session["auth"].encode()).hexdigest(),),
                )
            c.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), user["id"], now + 8 * 3600),
            )
            audit(c, user["id"], "signed in")
        session.clear()
        session.update(auth=token, csrf=secrets.token_urlsafe(24))
        return redirect(url_for("index"))

    @app.post("/logout")
    @role()
    def logout():
        with db(path, True) as c:
            c.execute(
                "DELETE FROM sessions WHERE digest=?",
                (hashlib.sha256(session["auth"].encode()).hexdigest(),),
            )
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @role()
    def index():
        with db(path) as c:
            done = {
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT course FROM completions WHERE owner=?", (g.user["id"],)
                )
            }
            active = c.execute(
                "SELECT id,course,state FROM labs WHERE owner=? AND state IN ('queued','ready','closing')",
                (g.user["id"],),
            ).fetchone()
            heartbeat = c.execute("SELECT value FROM config WHERE key='worker_seen'").fetchone()
        return render_template(
            "home.html",
            courses=COURSES,
            done=done,
            active=active,
            online=bool(heartbeat and int(heartbeat[0]) > time.time() - 20),
        )

    @app.post("/labs/start")
    @role()
    def launch():
        return redirect(
            url_for("lab", key=start(path, g.user["id"], request.form.get("course", "")))
        )

    @app.get("/labs/<key>")
    @role()
    def lab(key):
        with db(path) as c:
            row = c.execute(
                "SELECT id,course,state,reason,prompt,evidence,expires,tries FROM labs WHERE id=? AND owner=?",
                (key, g.user["id"]),
            ).fetchone()
        if not row:
            abort(404)
        return render_template(
            "lab.html",
            lab=row,
            course=COURSES[row["course"]],
            remaining=max(0, row["expires"] - int(time.time())),
        )

    @app.post("/labs/<key>/submit")
    @role()
    def answer(key):
        passed = submit(path, g.user["id"], key, request.form.get("answer", ""))
        flash(
            "Correct. Your completion is recorded."
            if passed
            else "That evidence ID does not match the case."
        )
        return redirect(url_for("lab", key=key))

    @app.post("/labs/<key>/close")
    @role()
    def stop(key):
        close(path, g.user["id"], g.user["role"], key)
        flash("Close requested. A fresh attempt is available after cleanup.")
        return redirect(url_for("index"))

    @app.post("/labs/<key>/reset")
    @role()
    def reset_lab(key):
        reset(path, g.user["id"], key)
        flash("Reset requested. Reopen your session when the worker finishes cleanup.")
        return redirect(url_for("index"))

    @app.get("/progress")
    @role()
    def progress():
        with db(path) as c:
            history = c.execute(
                "SELECT course,finished,seconds,tries FROM completions WHERE owner=? ORDER BY finished DESC,rowid DESC",
                (g.user["id"],),
            ).fetchall()
        return render_template("progress.html", history=history, courses=COURSES)

    @app.get("/control")
    @role("instructor", "admin")
    def control():
        with db(path) as c:
            running = c.execute(
                "SELECT l.id,u.name,l.course,l.state FROM labs l JOIN users u ON u.id=l.owner WHERE l.state IN ('queued','ready','closing') ORDER BY l.created"
            ).fetchall()
            stats = c.execute(
                "SELECT course,count(*) AS n,count(DISTINCT owner) AS learners,round(avg(seconds)) AS seconds,round(avg(tries),1) AS attempts FROM completions GROUP BY course"
            ).fetchall()
        return render_template("control.html", running=running, stats=stats, courses=COURSES)

    @app.post("/accounts")
    @role("admin")
    def new_user():
        try:
            account(
                path,
                request.form.get("name", ""),
                request.form.get("role", ""),
                request.form.get("password", ""),
            )
        except sqlite3.IntegrityError:
            raise Problem("Account name is already in use.") from None
        with db(path, True) as c:
            audit(c, g.user["id"], "account created")
        flash("Account created.")
        return redirect(url_for("control"))

    return app
