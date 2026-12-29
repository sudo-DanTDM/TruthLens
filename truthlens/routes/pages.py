from flask import Blueprint, current_app, render_template
from flask_login import current_user, login_required

from ..models import AnalysisHistory
from ..services.jobs import service_status

bp = Blueprint("pages", __name__)


@bp.get("/")
def home():
    done = AnalysisHistory.query.filter_by(status="done")
    counts = {"media": done.filter_by(kind="media").count(), "news": done.filter_by(kind="news").count()}
    return render_template("home.html", counts=counts)


def _missing(kind):
    names = [s["name"] for s in service_status(current_app.config) if s["used_for"] == kind and not s["ok"]]
    return names


@bp.get("/detect/media")
@login_required
def detect_media():
    return render_template("detect_media.html", missing=_missing("media"))


@bp.get("/detect/news")
@login_required
def detect_news():
    return render_template("detect_news.html", missing=_missing("news"))


@bp.get("/results/<public_id>")
@login_required
def result(public_id):
    from .api import visible_analysis
    analysis = visible_analysis(public_id)
    return render_template("result.html", analysis=analysis, own=analysis.user_id == current_user.id)


@bp.get("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


@bp.get("/privacy")
def privacy():
    return render_template("privacy.html")
