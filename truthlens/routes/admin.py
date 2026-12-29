from functools import wraps

from flask import Blueprint, abort, current_app, jsonify, render_template, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Admin, AnalysisHistory, Report, User, delete_analysis, delete_user, iso, now
from ..services.jobs import service_status
from .api import REASONS, bad, daily_counts, verdict_counts

bp = Blueprint("admin", __name__)


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _page(query):
    return query.paginate(page=max(1, request.args.get("page", 1, type=int)), per_page=15, error_out=False)


@bp.get("/admin")
@admin_required
def index():
    return render_template("admin.html")


@bp.get("/api/admin/overview")
@admin_required
def overview():
    query = AnalysisHistory.query
    return jsonify(
        totals={"users": User.query.count(), "blocked": User.query.filter_by(active=False).count(),
                "analyses": query.count(), "media": query.filter_by(kind="media").count(),
                "news": query.filter_by(kind="news").count(),
                "failed": query.filter(AnalysisHistory.status.in_(("failed", "unavailable"))).count(),
                "reports": Report.query.filter_by(status="open").count()},
        verdicts=verdict_counts(query), daily=daily_counts(query), services=service_status(current_app.config))


@bp.get("/api/admin/users")
@admin_required
def users():
    query = User.query
    term = request.args.get("q", "").strip()
    if term:
        query = query.filter(db.or_(User.name.icontains(term, autoescape=True), User.email.icontains(term, autoescape=True)))
    page = _page(query.order_by(User.id.desc()))
    counts = dict(db.session.query(AnalysisHistory.user_id, db.func.count()).filter(
        AnalysisHistory.user_id.in_([u.id for u in page.items])).group_by(AnalysisHistory.user_id).all())
    return jsonify(page=page.page, pages=page.pages, total=page.total, items=[
        {"id": u.id, "name": u.name, "email": u.email, "active": u.active, "admin": u.is_admin,
         "you": u.id == current_user.id, "analyses": counts.get(u.id, 0), "created_at": iso(u.created_at),
         "last_login_at": iso(u.last_login_at)} for u in page.items])


def _other_user(user_id):
    user = db.get_or_404(User, user_id)
    return None if user.id == current_user.id else user


@bp.patch("/api/admin/users/<int:user_id>")
@admin_required
def update_user(user_id):
    user = _other_user(user_id)
    if user is None:
        return bad("You cannot change your own access.", 409)
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    if isinstance(data.get("active"), bool):
        user.active = data["active"]
    if isinstance(data.get("admin"), bool):
        if data["admin"] and not user.admin:
            user.admin = Admin()
        elif not data["admin"]:
            user.admin = None
    db.session.commit()
    return jsonify(ok=True)


@bp.delete("/api/admin/users/<int:user_id>")
@admin_required
def remove_user(user_id):
    user = _other_user(user_id)
    if user is None:
        return bad("Delete your own account from the account page.", 409)
    if AnalysisHistory.query.filter_by(user_id=user.id, status="running").count():
        return bad("This user has an analysis running. Try again when it finishes.", 409)
    delete_user(user)
    return jsonify(ok=True)


@bp.get("/api/admin/analyses")
@admin_required
def analyses():
    query = AnalysisHistory.query
    if request.args.get("kind") in ("media", "news"):
        query = query.filter_by(kind=request.args["kind"])
    page = _page(query.order_by(AnalysisHistory.id.desc()))
    return jsonify(page=page.page, pages=page.pages, total=page.total,
                   items=[{**a.to_dict(), "user": a.user.email} for a in page.items])


@bp.get("/api/admin/reports")
@admin_required
def reports():
    query = Report.query
    if request.args.get("status") in ("open", "resolved", "dismissed"):
        query = query.filter_by(status=request.args["status"])
    page = _page(query.order_by(Report.id.desc()))
    return jsonify(page=page.page, pages=page.pages, total=page.total, items=[
        {"id": r.id, "reason": REASONS.get(r.reason, r.reason), "note": r.note, "status": r.status,
         "created_at": iso(r.created_at), "user": r.user.email, "analysis": r.analysis.to_dict()} for r in page.items])


@bp.patch("/api/admin/reports/<int:report_id>")
@admin_required
def close_report(report_id):
    row = db.get_or_404(Report, report_id)
    data = request.get_json(silent=True)
    action = data.get("action") if isinstance(data, dict) else None
    if action == "remove":
        if row.analysis.status == "running":
            return bad("Wait for the analysis to finish before removing it.", 409)
        delete_analysis(row.analysis)  # the report goes with it
        return jsonify(ok=True)
    if action not in ("resolved", "dismissed"):
        return bad("Choose resolve, dismiss or remove.")
    row.status, row.closed_at = action, now()
    db.session.commit()
    return jsonify(ok=True)
