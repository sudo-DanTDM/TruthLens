import os
from datetime import timedelta

from flask import Blueprint, abort, current_app, jsonify, request, send_file, url_for
from flask_login import current_user, login_required

from ..extensions import db, limiter
from ..models import (AnalysisHistory, NewsArticle, Report, UploadedMedia, delete_analysis, iso, now)
from ..services import jobs, uploads
from ..services.advice import next_steps
from ..services.errors import AnalysisError
from ..services.fetcher import valid_url

bp = Blueprint("api", __name__, url_prefix="/api")
REASONS = {"wrong": "The result looks wrong", "harmful": "Harmful or illegal content", "privacy": "Shows someone without consent",
           "other": "Something else"}


def user_key():
    return f"user:{current_user.get_id()}"


def bad(message, code=400):
    return jsonify(error=message), code


def visible_analysis(public_id):
    """The analysis if it is yours or you are an administrator, otherwise 404."""
    row = AnalysisHistory.query.filter_by(public_id=public_id).first()
    if row is None or (row.user_id != current_user.id and not current_user.is_admin):
        abort(404)
    return row


def _busy():
    active = AnalysisHistory.query.filter(AnalysisHistory.user_id == current_user.id,
                                          AnalysisHistory.status.in_(("queued", "running"))).count()
    return active >= current_app.config["MAX_ACTIVE_JOBS_PER_USER"]


def _start(analysis):
    db.session.add(analysis)
    db.session.commit()
    jobs.submit(current_app._get_current_object(), analysis.id)
    return jsonify(id=analysis.public_id, url=url_for("pages.result", public_id=analysis.public_id)), 202


@bp.get("/status")
def status():
    return jsonify(services=jobs.service_status(current_app.config))


@bp.post("/analyses/media")
@login_required
@limiter.limit("40 per hour", key_func=user_key)
def create_media():
    if _busy():
        return bad("You already have several analyses waiting. Let one finish first.", 429)
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return bad("Choose a file first.")
    try:
        info = uploads.store(upload, current_app.config)
    except AnalysisError as exc:
        return bad(str(exc))
    media = UploadedMedia(user_id=current_user.id, **info)
    db.session.add(media)
    db.session.flush()
    return _start(AnalysisHistory(user_id=current_user.id, kind="media", media_id=media.id))


@bp.post("/analyses/news")
@login_required
@limiter.limit("60 per hour", key_func=user_key)
def create_news():
    if _busy():
        return bad("You already have several analyses waiting. Let one finish first.", 429)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return bad("Send the headline, text or URL as JSON.")
    headline, body, url = (str(data.get(k) or "").strip() for k in ("headline", "text", "url"))
    headline = " ".join(headline.split())
    if not (headline or body or url):
        return bad("Enter a headline, an article or a URL.")
    if len(headline) > 500:
        return bad("Shorten the headline to 500 characters.")
    if len(body) > 30000:
        return bad("Shorten the article to 30,000 characters.")
    if url and (len(url) > 2000 or not valid_url(url)):
        return bad("Enter a full web address that starts with http:// or https://.")
    article = NewsArticle(user_id=current_user.id, headline=headline, body=body, url=url or None)
    db.session.add(article)
    db.session.flush()
    return _start(AnalysisHistory(user_id=current_user.id, kind="news", article_id=article.id))


@bp.get("/analyses")
@login_required
def list_analyses():
    query = AnalysisHistory.query.filter_by(user_id=current_user.id)
    if request.args.get("kind") in ("media", "news"):
        query = query.filter_by(kind=request.args["kind"])
    page = query.order_by(AnalysisHistory.id.desc()).paginate(
        page=max(1, request.args.get("page", 1, type=int)), per_page=10, error_out=False)
    return jsonify(items=[a.to_dict() for a in page.items], page=page.page, pages=page.pages, total=page.total)


def daily_counts(query, days=14):
    """Finished-or-not analyses per day and kind, oldest first, including empty days."""
    today = now().date()
    first = today - timedelta(days=days - 1)
    buckets = {(first + timedelta(days=i)).isoformat(): {"media": 0, "news": 0} for i in range(days)}
    rows = query.filter(AnalysisHistory.created_at >= first).with_entities(
        AnalysisHistory.created_at, AnalysisHistory.kind)
    for created, kind in rows:
        key = created.date().isoformat()
        if key in buckets:
            buckets[key][kind] += 1
    return [{"date": day, **counts} for day, counts in buckets.items()]


def verdict_counts(query):
    rows = dict(query.filter(AnalysisHistory.status == "done").with_entities(
        AnalysisHistory.verdict, db.func.count()).group_by(AnalysisHistory.verdict).all())
    return {k: rows.get(k, 0) for k in ("authentic", "suspicious", "manipulated", "inconclusive")}


@bp.get("/dashboard")
@login_required
def dashboard():
    query = AnalysisHistory.query.filter_by(user_id=current_user.id)
    files = UploadedMedia.query.filter_by(user_id=current_user.id).order_by(UploadedMedia.id.desc()).limit(6).all()
    ids = {a.media_id: a for a in query.filter(AnalysisHistory.media_id.in_([f.id for f in files] or [0]))}
    return jsonify(
        totals={"all": query.count(), "media": query.filter_by(kind="media").count(),
                "news": query.filter_by(kind="news").count()},
        verdicts=verdict_counts(query), daily=daily_counts(query),
        files=[{"name": f.original_name, "type": f.media_type, "size": f.size_bytes, "created_at": iso(f.created_at),
                "id": ids[f.id].public_id, "verdict": ids[f.id].verdict, "verdict_label": ids[f.id].verdict_label}
               for f in files if f.id in ids])


@bp.get("/analyses/<public_id>")
@login_required
@limiter.exempt
def get_analysis(public_id):
    a = visible_analysis(public_id)
    data = a.to_dict()
    if a.status == "done":
        data["next_steps"] = next_steps(a.kind, a.verdict)
        if a.deepfake:
            r, m = a.deepfake, a.media
            data["media"] = {
                "forgery_score": r.forgery_score, "ai_image_score": r.ai_image_score, "faces_found": r.faces_found,
                "frames_analysed": r.frames_analysed, "details": r.details, "size": m.size_bytes, "sha256": m.sha256,
                "duration": m.duration, "original": url_for("api.media_file", public_id=public_id, which="original"),
                "annotated": url_for("api.media_file", public_id=public_id, which="annotated") if r.annotated_name else None}
        if a.fakenews:
            r = a.fakenews
            data["news"] = {"classifier_score": r.classifier_score, "language_score": r.language_score,
                            "details": r.details, "headline": a.article.headline, "body": a.article.body, "url": a.article.url}
    return jsonify(data)


@bp.delete("/analyses/<public_id>")
@login_required
def remove_analysis(public_id):
    a = visible_analysis(public_id)
    if a.status == "running":
        return bad("Wait for the analysis to finish before deleting it.", 409)
    delete_analysis(a)
    return jsonify(ok=True)


@bp.get("/analyses/<public_id>/<any(original,annotated):which>")
@login_required
def media_file(public_id, which):
    a = visible_analysis(public_id)
    if which == "original" and a.media:
        name, mime = a.media.stored_name, a.media.mime
    elif which == "annotated" and a.deepfake and a.deepfake.annotated_name:
        name, mime = a.deepfake.annotated_name, "image/jpeg"
    else:
        abort(404)
    path = os.path.join(current_app.config["UPLOAD_DIR"], name)
    if not os.path.exists(path):
        abort(404)
    return send_file(path, mimetype=mime, conditional=True)


@bp.post("/analyses/<public_id>/report")
@login_required
@limiter.limit("20 per hour", key_func=user_key)
def report(public_id):
    a = visible_analysis(public_id)
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    if data.get("reason") not in REASONS:
        return bad("Choose a reason.")
    if Report.query.filter_by(analysis_id=a.id, user_id=current_user.id, status="open").first():
        return bad("You have already reported this result. An administrator will look at it.", 409)
    db.session.add(Report(analysis_id=a.id, user_id=current_user.id, reason=data["reason"],
                          note=str(data.get("note") or "").strip()[:1000]))
    db.session.commit()
    return jsonify(ok=True), 201
