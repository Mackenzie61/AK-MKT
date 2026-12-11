"""Register, log in and log out. The logged-in user is kept in Flask's signed session cookie."""

import logging
from functools import wraps

from flask import Blueprint, abort, redirect, render_template, request, session, url_for

import accounts

auth_bp = Blueprint("auth", __name__)
log = logging.getLogger("akmkt.auth")


def current_user():
    """The logged-in user as a dict (user_id, name, is_admin), or None."""
    if "user_id" not in session:
        return None
    return {"user_id": session["user_id"], "name": session.get("name", ""),
            "is_admin": session.get("is_admin", False)}


def login_required(view):
    """Send logged-out visitors to the login page, then back to where they were headed."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Only administrators may use the page. Everyone else gets a 403 (or the login page)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if not accounts.is_admin(user["user_id"]):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _safe_next(target):
    """Only allow redirects to pages on this site, never to another website."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("home")


def _start_session(user):
    session.clear()  # drop anything left over from before the login
    session["user_id"] = user["user_id"]
    session["name"] = user["name"]
    session["is_admin"] = user["is_admin"]


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    next_url = request.values.get("next", "")
    if request.method == "GET":
        return render_template("register.html", next_url=next_url)

    name = request.form.get("name", "")
    email = request.form.get("email", "")
    user, error = accounts.create_user(name, email, request.form.get("password", ""))
    if error:
        return render_template("register.html", error=error, name=name, email=email,
                               next_url=next_url), 400
    log.info("registered user=%s", user["user_id"])
    _start_session(user)
    return redirect(_safe_next(next_url))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    next_url = request.values.get("next", "")
    if request.method == "GET":
        return render_template("login.html", next_url=next_url)

    email = request.form.get("email", "")
    user = accounts.authenticate(email, request.form.get("password", ""))
    if user is None:
        # Passwords and email addresses are never written to the log.
        log.warning("login failed client=%s", request.remote_addr)
        # Same message whether the email or the password was wrong.
        return render_template("login.html", error="Invalid email or password.",
                               email=email, next_url=next_url), 401
    log.info("login ok user=%s", user["user_id"])
    _start_session(user)
    return redirect(_safe_next(next_url))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))
