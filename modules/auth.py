import os
import json
import secrets
import hmac
import time

from pathlib import Path
from datetime import timedelta

from flask import (
    request, session, redirect,
    render_template, jsonify, url_for
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


BASE = Path(__file__).resolve().parent.parent
AUTH_FILE = BASE / "config/auth.json"
SECRET_FILE = BASE / "config/secret.key"

attempts = {}


def save_password(username, password):
    data = {
        "username": username,
        "password_hash": generate_password_hash(
            password, method="scrypt"
        ),
        "revision": secrets.token_hex(16)
    }

    temp = AUTH_FILE.with_suffix(".tmp")

    fd = os.open(
        temp,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600
    )

    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=4)

    os.replace(temp, AUTH_FILE)
    AUTH_FILE.chmod(0o600)


def credentials():
    return json.loads(AUTH_FILE.read_text())


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)

    return session["csrf"]


def valid_csrf():
    return hmac.compare_digest(
        session.get("csrf", ""),
        request.form.get("csrf", "")
    ) and bool(session.get("csrf"))


def init_auth(app):

    if not SECRET_FILE.exists():
        fd = os.open(
            SECRET_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600
        )

        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))

    app.secret_key = SECRET_FILE.read_text().strip()

    app.config.update(
        SESSION_COOKIE_NAME="asm_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=24),
        SESSION_REFRESH_EACH_REQUEST=False
    )

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def require_login():

        if request.endpoint in ("static", "login"):
            return

        data = credentials()

        if (
            session.get("username") == data["username"]
            and session.get("revision") == data["revision"]
        ):
            return

        if request.path.startswith("/api/"):
            return jsonify({
                "error": "Authentication required"
            }), 401

        return redirect(url_for("login"))

    @app.after_request
    def security_headers(response):

        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():

        error = None

        if request.method == "POST":

            if not valid_csrf():
                return "Invalid CSRF token", 403

            now = time.monotonic()

            ip = request.headers.get(
                "X-Real-IP", request.remote_addr
            )

            for key in list(attempts):
                attempts[key] = [
                    x for x in attempts[key]
                    if now - x < 300
                ]

                if not attempts[key]:
                    del attempts[key]

            recent = attempts.setdefault(ip, [])

            if len(recent) >= 5:
                error = "too_many_attempts"

            else:
                data = credentials()

                username = request.form.get(
                    "username", ""
                )

                password = request.form.get(
                    "password", ""
                )

                if (
                    len(password) <= 256
                    and check_password_hash(
                        data["password_hash"], password
                    )
                    and username == data["username"]
                ):
                    session.clear()
                    session.permanent = True

                    session["username"] = username
                    session["revision"] = data["revision"]

                    attempts.pop(ip, None)

                    return redirect("/")

                recent.append(now)
                error = "invalid_credentials"

        return render_template(
            "login.html", error=error
        )

    @app.route("/logout", methods=["POST"])
    def logout():

        if not valid_csrf():
            return "Invalid CSRF token", 403

        session.clear()

        return redirect(url_for("login"))

    @app.route("/account", methods=["GET", "POST"])
    def account():

        error = None

        if request.method == "POST":

            if not valid_csrf():
                return "Invalid CSRF token", 403

            data = credentials()

            old = request.form.get("old_password", "")
            new = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")

            if len(old) > 256 or not check_password_hash(
                data["password_hash"], old
            ):
                error = "wrong_password"

            elif not 8 <= len(new) <= 256:
                error = "password_length"

            elif new != confirm:
                error = "password_mismatch"

            else:
                save_password(data["username"], new)

                session.clear()

                return redirect(url_for("login"))

        return render_template(
            "account.html", error=error
        )
