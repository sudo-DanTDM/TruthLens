"""TruthLens application factory."""
import logging
import os

from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import Config
from .extensions import csrf, db, limiter, login_manager


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(connection, _record):
    if connection.__class__.__module__.startswith("sqlite3"):
        cur = connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


def create_app(overrides=None):
    app = Flask(__name__, instance_path=os.path.join(Config.BASE_DIR, "instance"))
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.from_object(Config)
    app.config.update(overrides or {})
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = Config.persistent_secret(app.instance_path)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    logging.basicConfig(level=logging.INFO)

    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)

    from . import cli, models
    from .routes import admin, api, auth, pages

    for module in (pages, auth, api, admin):
        app.register_blueprint(module.bp)
    cli.register(app)

    with app.app_context():
        db.create_all()
        models.fail_interrupted_analyses()

    _security_headers(app)
    _error_handlers(app)
    app.jinja_env.globals["VERDICTS"] = models.VERDICTS
    return app


def _security_headers(app):
    @app.after_request
    def add(resp):
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
            "style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.endpoint != "static":
            resp.headers.setdefault("Cache-Control", "private, no-store")
        return resp


def _error_handlers(app):
    def respond(code, message, title):
        if request.path.startswith("/api/"):
            return jsonify(error=message), code
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return respond(400, "Your session expired. Reload the page and try again.", "Session expired")

    @app.errorhandler(403)
    def forbidden(_e):
        return respond(403, "Your account does not have access to this page.", "No access")

    @app.errorhandler(404)
    def missing(_e):
        return respond(404, "This page or result does not exist, or it belongs to another account.", "Not found")

    @app.errorhandler(405)
    def method(_e):
        return respond(405, "That action is not supported here.", "Not supported")

    @app.errorhandler(413)
    def too_large(_e):
        mb = app.config["MAX_VIDEO_BYTES"] // 2**20
        return respond(413, f"That file is too large. The limit is {mb} MB.", "File too large")

    @app.errorhandler(429)
    def slow_down(_e):
        return respond(429, "Too many requests. Wait a few minutes and try again.", "Too many requests")

    @app.errorhandler(500)
    def broken(_e):
        db.session.rollback()
        return respond(500, "Something failed on the server. The error has been logged.", "Server error")
