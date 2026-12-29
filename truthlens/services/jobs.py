"""Runs analyses one at a time in a background thread and saves the outcome."""
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor

from ..extensions import db
from ..models import AnalysisHistory, DeepfakeResult, FakeNewsResult, now
from . import media, news
from .errors import AnalysisError, Unavailable

log = logging.getLogger(__name__)
# One worker: the models use every CPU core, so parallel jobs would only slow each other down.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")


def submit(app, analysis_id):
    if app.config.get("RUN_JOBS_INLINE"):
        _run(app, analysis_id)
    else:
        _pool.submit(_run, app, analysis_id)


def _run(app, analysis_id):
    with app.app_context():
        analysis = db.session.get(AnalysisHistory, analysis_id)
        if analysis is None:  # deleted while waiting
            return

        def progress(percent, stage):
            analysis.progress, analysis.stage = percent, stage
            db.session.commit()

        try:
            analysis.status = "running"
            progress(5, "Starting")
            if analysis.kind == "media":
                _media(app, analysis, progress)
            else:
                _news(app, analysis, progress)
            analysis.status, analysis.progress, analysis.stage = "done", 100, "Finished"
            analysis.finished_at = now()
            db.session.commit()
        except Unavailable as exc:
            _stop(analysis_id, "unavailable", str(exc))
        except AnalysisError as exc:
            _stop(analysis_id, "failed", str(exc))
        except Exception:
            log.exception("Analysis %s failed", analysis_id)
            _stop(analysis_id, "failed", "The analysis stopped because of a server error. The error has been logged.")


def _stop(analysis_id, status, message):
    db.session.rollback()
    analysis = db.session.get(AnalysisHistory, analysis_id)
    if analysis:
        analysis.status, analysis.error, analysis.finished_at = status, message, now()
        db.session.commit()


def _apply(analysis, result):
    analysis.verdict = result["verdict"]
    analysis.confidence = result["confidence"]
    analysis.summary = result["summary"]


def _media(app, analysis, progress):
    item = analysis.media
    name = f"{uuid.uuid4().hex}.jpg"
    out_path = f"{app.config['UPLOAD_DIR']}/{name}"
    run = media.analyse_image if item.media_type == "image" else media.analyse_video
    result = run(item.path, app.config, out_path, progress)
    _apply(analysis, result)
    analysis.deepfake = DeepfakeResult(
        forgery_score=result["forgery_score"], ai_image_score=result["ai_image_score"],
        faces_found=result["faces_found"], frames_analysed=result["frames_analysed"],
        annotated_name=name if result["annotated"] else None, details=result["details"])


def _news(app, analysis, progress):
    article = analysis.article
    result = news.analyse_news(article.headline, article.body, article.url, app.config, progress)
    _apply(analysis, result)
    article.headline, article.body = result["headline"][:500], result["body"]
    analysis.fakenews = FakeNewsResult(classifier_score=result["classifier_score"],
                                       language_score=result["language_score"], details=result["details"])


def service_status(config):
    """What is installed and configured right now, without loading any model."""
    import os
    files = {**media.models.files(config["MODEL_DIR"]), **news.models.files(config["MODEL_DIR"])}
    ready = {name: all(os.path.exists(p) for p in paths) for name, paths in files.items()}
    return [
        {"name": "Face manipulation model", "ok": ready["face_forgery"] and ready["yunet"], "used_for": "media"},
        {"name": "AI-generated image model", "ok": ready["ai_image"], "used_for": "media"},
        {"name": "Writing-style model", "ok": ready["news"], "used_for": "news"},
        {"name": "Claim comparison model", "ok": ready["nli"], "used_for": "news"},
        {"name": "Published fact-check ratings", "ok": bool(config["GOOGLE_FACTCHECK_API_KEY"]), "used_for": "news"},
        {"name": "Trusted news search", "ok": config["ENABLE_GOOGLE_NEWS"], "used_for": "news"},
    ]
