"""Database tables."""
import os
import uuid
from datetime import datetime, timezone

from flask import current_app
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager

VERDICTS = {
    "authentic": "Likely Authentic",
    "suspicious": "Suspicious",
    "manipulated": "Likely Manipulated / Misleading",
    "inconclusive": "Inconclusive",
}


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value):
    return value.isoformat() + "Z" if value else None


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    last_login_at = db.Column(db.DateTime)
    admin = db.relationship("Admin", uselist=False, back_populates="user",
                            foreign_keys="Admin.user_id", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self):
        return self.active

    @property
    def is_admin(self):
        return self.admin is not None


class Admin(db.Model):
    """One row per user who holds administrator rights."""
    __tablename__ = "admins"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    granted_at = db.Column(db.DateTime, nullable=False, default=now)
    user = db.relationship("User", back_populates="admin", foreign_keys=[user_id])


class UploadedMedia(db.Model):
    __tablename__ = "uploaded_media"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(80), unique=True, nullable=False)
    media_type = db.Column(db.String(10), nullable=False)  # image | video
    mime = db.Column(db.String(40), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    width = db.Column(db.Integer)
    height = db.Column(db.Integer)
    duration = db.Column(db.Float)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    @property
    def path(self):
        return os.path.join(current_app.config["UPLOAD_DIR"], self.stored_name)


class NewsArticle(db.Model):
    __tablename__ = "news_articles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    headline = db.Column(db.String(500), nullable=False, default="")
    body = db.Column(db.Text, nullable=False, default="")
    url = db.Column(db.String(2000))
    created_at = db.Column(db.DateTime, nullable=False, default=now)


class AnalysisHistory(db.Model):
    """One row per analysis request, whatever its kind."""
    __tablename__ = "analysis_history"
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)  # media | news
    media_id = db.Column(db.ForeignKey("uploaded_media.id", ondelete="CASCADE"))
    article_id = db.Column(db.ForeignKey("news_articles.id", ondelete="CASCADE"))
    status = db.Column(db.String(12), nullable=False, default="queued")  # queued running done failed unavailable
    stage = db.Column(db.String(120), nullable=False, default="Waiting to start")
    progress = db.Column(db.Integer, nullable=False, default=0)
    verdict = db.Column(db.String(16))
    confidence = db.Column(db.Float)
    summary = db.Column(db.Text)
    error = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=now, index=True)
    finished_at = db.Column(db.DateTime)

    user = db.relationship("User")
    media = db.relationship("UploadedMedia")
    article = db.relationship("NewsArticle")
    deepfake = db.relationship("DeepfakeResult", uselist=False, cascade="all, delete-orphan")
    fakenews = db.relationship("FakeNewsResult", uselist=False, cascade="all, delete-orphan")
    reports = db.relationship("Report", cascade="all, delete-orphan", back_populates="analysis")

    @property
    def title(self):
        if self.media:
            return self.media.original_name
        if self.article:
            return self.article.headline or self.article.url or self.article.body[:90]
        return "Removed item"

    @property
    def verdict_label(self):
        return VERDICTS.get(self.verdict)

    def to_dict(self):
        return {
            "id": self.public_id, "kind": self.kind, "title": self.title,
            "media_type": self.media.media_type if self.media else None,
            "status": self.status, "stage": self.stage, "progress": self.progress,
            "verdict": self.verdict, "verdict_label": self.verdict_label,
            "confidence": self.confidence, "summary": self.summary, "error": self.error,
            "created_at": iso(self.created_at), "finished_at": iso(self.finished_at),
        }


class DeepfakeResult(db.Model):
    __tablename__ = "deepfake_results"
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.ForeignKey("analysis_history.id", ondelete="CASCADE"), unique=True, nullable=False)
    forgery_score = db.Column(db.Float)     # face manipulation model, null when no face was scored
    ai_image_score = db.Column(db.Float)    # AI-generated image model
    faces_found = db.Column(db.Integer, nullable=False, default=0)
    frames_analysed = db.Column(db.Integer, nullable=False, default=1)
    annotated_name = db.Column(db.String(80))
    details = db.Column(db.JSON, nullable=False, default=dict)


class FakeNewsResult(db.Model):
    __tablename__ = "fake_news_results"
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.ForeignKey("analysis_history.id", ondelete="CASCADE"), unique=True, nullable=False)
    classifier_score = db.Column(db.Float)  # writing-style model, null when not run
    language_score = db.Column(db.Float)
    details = db.Column(db.JSON, nullable=False, default=dict)


class Report(db.Model):
    """A result or upload that a user flagged for an administrator."""
    __tablename__ = "reports"
    id = db.Column(db.Integer, primary_key=True)
    analysis_id = db.Column(db.ForeignKey("analysis_history.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason = db.Column(db.String(30), nullable=False)
    note = db.Column(db.String(1000), nullable=False, default="")
    status = db.Column(db.String(12), nullable=False, default="open")  # open | resolved | dismissed
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    closed_at = db.Column(db.DateTime)
    analysis = db.relationship("AnalysisHistory", back_populates="reports")
    user = db.relationship("User")


@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    return user if user and user.active else None


def fail_interrupted_analyses():
    """Jobs live in this process, so anything unfinished at start-up was cut off."""
    AnalysisHistory.query.filter(AnalysisHistory.status.in_(("queued", "running"))).update(
        {"status": "failed", "error": "The server restarted before this analysis finished. Run it again.",
         "finished_at": now()}, synchronize_session=False)
    db.session.commit()


def _remove_file(name):
    if name:
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], name))
        except FileNotFoundError:
            pass


def delete_analysis(analysis):
    """Delete an analysis together with its upload, article text and generated files."""
    files = [analysis.deepfake.annotated_name if analysis.deepfake else None,
             analysis.media.stored_name if analysis.media else None]
    media, article = analysis.media, analysis.article
    db.session.delete(analysis)
    db.session.flush()
    for row in (media, article):
        if row:
            db.session.delete(row)
    db.session.commit()
    for name in files:
        _remove_file(name)


def delete_user(user):
    for analysis in AnalysisHistory.query.filter_by(user_id=user.id).all():
        delete_analysis(analysis)
    Report.query.filter_by(user_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
