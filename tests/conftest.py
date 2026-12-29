import re

import pytest

from truthlens import create_app
from truthlens.extensions import db
from truthlens.models import Admin, User

PASSWORD = "correct-horse-9"


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True, "SECRET_KEY": "test", "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "UPLOAD_DIR": str(tmp_path / "uploads"), "MODEL_DIR": str(tmp_path / "no-models"), "RUN_JOBS_INLINE": True,
        "RATELIMIT_ENABLED": False, "ENABLE_GOOGLE_NEWS": False, "GOOGLE_FACTCHECK_API_KEY": "",
    })


@pytest.fixture
def make_client(app):
    """A logged-in client. CSRF stays on, so tests send the token as the browser does."""
    def make(email="a@example.com", admin=False):
        with app.app_context():
            user = User(name=email.split("@")[0], email=email)
            user.set_password(PASSWORD)
            if admin:
                user.admin = Admin()
            db.session.add(user)
            db.session.commit()
        client = app.test_client()
        page = client.get("/login").get_data(as_text=True)
        token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        resp = client.post("/login", data={"email": email, "password": PASSWORD, "csrf_token": token})
        assert resp.status_code == 302
        page = client.get("/dashboard").get_data(as_text=True)
        client.environ_base["HTTP_X_CSRFTOKEN"] = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        return client
    return make


@pytest.fixture
def client(make_client):
    return make_client()
