import os
import secrets

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.getenv("SECRET_KEY") or None
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or "sqlite:///truthlens.db"

    UPLOAD_DIR = os.path.join(BASE_DIR, "instance", "uploads")
    MODEL_DIR = os.getenv("MODEL_DIR") or os.path.join(BASE_DIR, "models")
    MAX_IMAGE_BYTES = 15 * 2**20
    MAX_VIDEO_BYTES = 100 * 2**20
    MAX_CONTENT_LENGTH = MAX_VIDEO_BYTES + 2**20
    MAX_IMAGE_PIXELS = 50_000_000
    MAX_VIDEO_SECONDS = 600
    VIDEO_FRAMES = 16
    MAX_ACTIVE_JOBS_PER_USER = 3

    GOOGLE_FACTCHECK_API_KEY = os.getenv("GOOGLE_FACTCHECK_API_KEY", "").strip()
    ENABLE_GOOGLE_NEWS = os.getenv("ENABLE_GOOGLE_NEWS", "1") == "1"

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    WTF_CSRF_TIME_LIMIT = None
    RATELIMIT_STORAGE_URI = "memory://"

    @staticmethod
    def persistent_secret(instance_path):
        path = os.path.join(instance_path, "secret_key")
        if os.path.exists(path):
            with open(path, encoding="ascii") as fh:
                return fh.read().strip()
        key = secrets.token_hex(32)
        with open(path, "w", encoding="ascii") as fh:
            fh.write(key)
        return key
