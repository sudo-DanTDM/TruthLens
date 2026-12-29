"""Accounts, access control, uploads and the rule that nothing is ever made up."""
import io
import os
import re

import cv2
import numpy as np
import pytest
from PIL import Image

from truthlens.models import AnalysisHistory, UploadedMedia, User
from truthlens.routes.auth import safe_next
from truthlens.services import jobs, media


def png(size=(300, 300)):
    buf = io.BytesIO()
    Image.new("RGB", size, "navy").save(buf, "PNG")
    return buf.getvalue()


def upload(client, data, name):
    return client.post("/api/analyses/media", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


RESULT = {"verdict": "suspicious", "confidence": 0.6, "summary": "s", "forgery_score": 0.6, "ai_image_score": 0.1,
          "faces_found": 1, "frames_analysed": 1, "annotated": False, "details": {"faces": []}}


@pytest.fixture
def fake_model(monkeypatch):
    monkeypatch.setattr(media, "analyse_image", lambda *a: RESULT)


def test_public_pages_and_login_wall(app):
    c = app.test_client()
    assert c.get("/").status_code == 200 and c.get("/privacy").status_code == 200
    for path in ("/dashboard", "/detect/media", "/detect/news", "/admin"):
        assert c.get(path).status_code == 302
    assert c.get("/api/analyses").status_code == 401


def test_register_hashes_password_and_rejects_bad_input(app):
    c = app.test_client()
    token = re.search(r'csrf-token" content="([^"]+)"', c.get("/register").get_data(as_text=True)).group(1)
    form = {"name": "Asha", "email": "Asha@Example.com", "password": "short", "csrf_token": token}
    assert c.post("/register", data=form).status_code == 400
    assert c.post("/register", data={**form, "password": "a-long-password"}).status_code == 302
    with app.app_context():
        user = User.query.one()
        assert user.email == "asha@example.com" and "a-long-password" not in user.password_hash


def test_csrf_is_enforced(client):
    del client.environ_base["HTTP_X_CSRFTOKEN"]
    assert client.post("/api/analyses/news", json={"headline": "x"}).status_code == 400


@pytest.mark.parametrize("target", ["//evil.com", "https://evil.com", "/\\evil.com", "javascript:alert(1)", "", None])
def test_redirect_stays_on_site(app, target):
    with app.test_request_context():
        assert safe_next(target) == "/dashboard"
        assert safe_next("/detect/news") == "/detect/news"


@pytest.mark.parametrize("data,name", [
    (b"MZ" + b"\0" * 100, "virus.png"), (png(), "photo.mp4"), (b"<svg/>", "a.svg"), (b"", "a.png"),
    (b"\x89PNG\r\n\x1a\n" + b"junk" * 50, "broken.png"), (b"\0\0\0\x18ftypmp42" + b"\0" * 200, "broken.mp4")])
def test_bad_uploads_are_refused_and_not_kept(app, client, data, name):
    resp = upload(client, data, name)
    assert resp.status_code == 400 and resp.json["error"]
    assert os.listdir(app.config["UPLOAD_DIR"]) == []


def test_size_limit(app, client):
    app.config["MAX_IMAGE_BYTES"] = 10
    assert "too large" in upload(client, png(), "a.png").json["error"]


def test_missing_models_give_unavailable_not_a_result(client):
    a = client.get(f"/api/analyses/{upload(client, png(), 'a.png').json['id']}").json
    assert a["status"] == "unavailable" and a["verdict"] is None and a["confidence"] is None and "media" not in a


def test_news_without_models_or_sources_is_unavailable(client, monkeypatch):
    from truthlens.services import sources
    from truthlens.services.errors import Unavailable

    def down(*_a):
        raise Unavailable("offline")
    monkeypatch.setattr(sources, "wikipedia", down)
    made = client.post("/api/analyses/news", json={"headline": "The moon is made of green cheese"}).json
    a = client.get(f"/api/analyses/{made['id']}").json
    assert a["status"] == "unavailable" and a["verdict"] is None


def test_crash_is_reported_as_failure(client, monkeypatch):
    monkeypatch.setattr(media, "analyse_image", lambda *a: 1 / 0)
    a = client.get(f"/api/analyses/{upload(client, png(), 'a.png').json['id']}").json
    assert a["status"] == "failed" and "division" not in a["error"]


def test_result_is_private_and_deletable(app, make_client, fake_model):
    owner, other, admin = make_client("a@example.com"), make_client("b@example.com"), make_client("c@example.com", admin=True)
    pid = upload(owner, png(), "../../me.png").json["id"]
    data = owner.get(f"/api/analyses/{pid}").json
    assert data["title"] == "me.png" and data["verdict"] == "suspicious" and data["next_steps"]
    file_url = data["media"]["original"]
    for path in (f"/results/{pid}", f"/api/analyses/{pid}", file_url):
        assert owner.get(path).status_code == 200 and other.get(path).status_code == 404 and admin.get(path).status_code == 200
        assert app.test_client().get(path).status_code in (302, 401)
    assert other.delete(f"/api/analyses/{pid}").status_code == 404
    assert owner.delete(f"/api/analyses/{pid}").status_code == 200
    assert os.listdir(app.config["UPLOAD_DIR"]) == []
    with app.app_context():
        assert AnalysisHistory.query.count() == 0 and UploadedMedia.query.count() == 0


def test_dashboard_counts(client, fake_model):
    upload(client, png(), "a.png")
    d = client.get("/api/dashboard").json
    assert d["totals"] == {"all": 1, "media": 1, "news": 0} and d["verdicts"]["suspicious"] == 1
    assert len(d["daily"]) == 14 and d["daily"][-1]["media"] == 1 and d["files"][0]["name"] == "a.png"


def test_admin_area(app, make_client, fake_model):
    user, admin = make_client("a@example.com"), make_client("c@example.com", admin=True)
    assert user.get("/admin").status_code == 403 and user.get("/api/admin/users").status_code == 403
    pid = upload(user, png(), "a.png").json["id"]
    assert user.post(f"/api/analyses/{pid}/report", json={"reason": "wrong", "note": "n"}).status_code == 201
    assert user.post(f"/api/analyses/{pid}/report", json={"reason": "wrong"}).status_code == 409
    assert admin.get("/api/admin/overview").json["totals"]["reports"] == 1
    report = admin.get("/api/admin/reports?status=open").json["items"][0]
    users = {u["email"]: u for u in admin.get("/api/admin/users").json["items"]}
    assert admin.patch(f"/api/admin/users/{users['c@example.com']['id']}", json={"active": False}).status_code == 409
    assert admin.patch(f"/api/admin/users/{users['a@example.com']['id']}", json={"active": False}).status_code == 200
    assert user.get("/api/analyses").status_code == 401  # blocked at once
    assert admin.patch(f"/api/admin/reports/{report['id']}", json={"action": "remove"}).status_code == 200
    assert admin.get(f"/api/analyses/{pid}").status_code == 404
    assert admin.delete(f"/api/admin/users/{users['a@example.com']['id']}").status_code == 200


def test_security_headers(app):
    h = app.test_client().get("/").headers
    assert "script-src 'self'" in h["Content-Security-Policy"] and h["X-Content-Type-Options"] == "nosniff"


def test_video_frames_are_sampled(tmp_path):
    path = str(tmp_path / "v.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 64))
    for i in range(40):
        out.write(np.full((64, 64, 3), i * 6, np.uint8))
    out.release()
    frames = list(media.sample_frames(path, 8))
    assert len(frames) == 8 and frames[0][0] < frames[-1][0] <= 4


def test_unfinished_jobs_are_closed_on_restart(app, client, monkeypatch):
    monkeypatch.setattr(jobs, "submit", lambda *a: None)
    pid = upload(client, png(), "a.png").json["id"]
    from truthlens.models import fail_interrupted_analyses
    with app.app_context():
        fail_interrupted_analyses()
    assert client.get(f"/api/analyses/{pid}").json["status"] == "failed"
