"""Checks an uploaded file by its content, then stores it outside the web root."""
import hashlib
import os
import uuid

import cv2
from PIL import Image

from .errors import AnalysisError

ALLOWED = {"jpg": "image", "jpeg": "image", "png": "image", "mp4": "video"}


def sniff(head):
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if head[4:8] == b"ftyp" and head[8:12] != b"qt  ":
        return "mp4", "video/mp4"
    return None, None


def clean_name(name):
    name = os.path.basename((name or "").replace("\\", "/"))
    return "".join(c for c in name if c.isprintable())[-200:] or "upload"


def store(upload, cfg):
    """Validate and save. Returns the column values for UploadedMedia."""
    name = clean_name(upload.filename)
    kind = ALLOWED.get(name.rsplit(".", 1)[-1].lower() if "." in name else "")
    if not kind:
        raise AnalysisError("Choose a JPG or PNG picture, or an MP4 video.")
    ext, mime = sniff(upload.stream.read(16))
    upload.stream.seek(0)
    if not ext or ALLOWED[ext] != kind:
        raise AnalysisError("The file's content does not match its name. Choose a real JPG, PNG or MP4 file.")

    limit = cfg["MAX_IMAGE_BYTES"] if kind == "image" else cfg["MAX_VIDEO_BYTES"]
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(cfg["UPLOAD_DIR"], stored)
    digest, size = hashlib.sha256(), 0
    try:
        with open(path, "wb") as fh:
            while chunk := upload.stream.read(2**20):
                size += len(chunk)
                if size > limit:
                    raise AnalysisError(f"That {'picture' if kind == 'image' else 'video'} is too large. "
                                        f"The limit is {limit // 2**20} MB.")
                digest.update(chunk)
                fh.write(chunk)
        width, height, duration = _probe(path, kind, cfg)
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        raise
    return {"original_name": name, "stored_name": stored, "media_type": kind, "mime": mime, "size_bytes": size,
            "sha256": digest.hexdigest(), "width": width, "height": height, "duration": duration}


def _probe(path, kind, cfg):
    if kind == "image":
        try:
            with Image.open(path) as image:
                size = image.size
                image.verify()
        except Exception as exc:
            raise AnalysisError("The picture could not be opened. It may be damaged.") from exc
        if size[0] * size[1] > cfg["MAX_IMAGE_PIXELS"]:
            raise AnalysisError("The picture has too many pixels. Resize it and try again.")
        return size[0], size[1], None
    cap = cv2.VideoCapture(path)
    try:
        frames, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
        ok, _ = cap.read()
        if not ok or frames < 1 or fps <= 0:
            raise AnalysisError("The video could not be read. It may be damaged or use an unsupported codec.")
        duration = frames / fps
        if duration > cfg["MAX_VIDEO_SECONDS"]:
            raise AnalysisError(f"The video is longer than {cfg['MAX_VIDEO_SECONDS'] // 60} minutes. Trim it and try again.")
        return int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), round(duration, 2)
    finally:
        cap.release()
