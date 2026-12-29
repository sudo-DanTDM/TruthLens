import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db, limiter
from ..models import Admin, User, delete_user, now

bp = Blueprint("auth", __name__)
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}")
COMMON = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123", "iloveyou1"}
# Compared against when the email is unknown, so both cases take the same time.
_DUMMY_HASH = generate_password_hash("not a real password")


def password_problem(password):
    if len(password) < 8:
        return "Use a password with at least 8 characters."
    if len(password) > 128:
        return "Use a password with at most 128 characters."
    if password.lower() in COMMON or password.isdigit():
        return "That password is easy to guess. Choose another."
    return None


def safe_next(target):
    """Only follow redirects to paths on this site."""
    if target and re.match(r"^/(?![/\\])[^\\\r\n\t]*$", target):
        return target
    return url_for("pages.dashboard")


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))
    if request.method == "POST":
        name = " ".join(request.form.get("name", "").split())
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        problem = None
        if not 1 <= len(name) <= 80:
            problem = "Enter your name (up to 80 characters)."
        elif len(email) > 254 or not EMAIL.fullmatch(email):
            problem = "Enter a valid email address."
        else:
            problem = password_problem(password)
        if not problem and User.query.filter_by(email=email).first():
            problem = "An account with this email already exists. Log in instead."
        if not problem:
            user = User(name=name, email=email, last_login_at=now())
            user.set_password(password)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                problem = "An account with this email already exists. Log in instead."
            else:
                login_user(user)
                return redirect(safe_next(request.args.get("next")))
        flash(problem, "error")
        return render_template("register.html", name=name, email=email), 400
    return render_template("register.html", name="", email="")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute; 50 per hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        valid = check_password_hash(user.password_hash if user else _DUMMY_HASH, password)
        if user and valid and user.active:
            user.last_login_at = now()
            db.session.commit()
            login_user(user, remember=bool(request.form.get("remember")))
            return redirect(safe_next(request.args.get("next")))
        if user and valid:
            flash("This account has been blocked by an administrator.", "error")
        else:
            flash("The email or password is not correct.", "error")
        return render_template("login.html", email=email), 401
    return render_template("login.html", email=email)


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("pages.home"))


@bp.route("/account", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per minute", methods=["POST"])
def account():
    if request.method == "POST":
        user = db.session.get(User, current_user.id)
        action = request.form.get("action")
        if not user.check_password(request.form.get("current_password", "")):
            flash("Your current password is not correct.", "error")
        elif action == "password":
            problem = password_problem(request.form.get("new_password", ""))
            if not problem:
                user.set_password(request.form["new_password"])
                db.session.commit()
            flash(problem or "Password changed.", "error" if problem else "success")
        elif action == "delete":
            if user.is_admin and Admin.query.count() == 1:
                flash("You are the only administrator. Give another user admin rights first.", "error")
            else:
                logout_user()
                delete_user(user)
                flash("Your account and all your data have been deleted.", "success")
                return redirect(url_for("pages.home"))
        return redirect(url_for("auth.account"))
    return render_template("account.html")
