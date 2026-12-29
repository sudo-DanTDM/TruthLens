"""Image and video analysis.

Two published detectors answer two different questions:

* face_forgery: was this face swapped or re-animated? CLIP ViT-L/14 tuned on
  FaceForensics++ (Yermakov, Cech and Matas, arXiv 2503.19683).
* ai_image: was the whole picture produced by a generator? SwinV2 classifier
  haywoodsloan/ai-image-detector-deploy.

OpenCV finds and aligns faces and extracts video frames.
"""
import os
import re
import threading

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageOps

from .errors import AnalysisError, Unavailable

FACE = "face_forgery"
AI = "ai_image"

# Score bands. See scripts/validate_models.py for the check behind them.
HIGH, LOW = 0.70, 0.40
# Below about 100 pixels genuine faces start to score like fakes (0.44 rose to 0.82 for
# one test face at 50 pixels), while fakes keep their score. So small faces are not scored.
MIN_FACE = 96
TOO_SMALL = f"No face at least {MIN_FACE} pixels wide was found. Smaller faces are not scored, because they cause false alarms."
MAX_FACES = 5
CROP = 256
CONFIDENCE_CAP = 0.95  # no prediction is ever shown as certain

CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], np.float32)

GENERATOR_TAGS = re.compile(
    r"stable[ _-]?diffusion|midjourney|dall[ -]?e|firefly|comfyui|automatic1111|invokeai|"
    r"novelai|imagen|flux\.?1|trainedAlgorithmicMedia|made with google ai", re.I)
EDITOR_TAGS = re.compile(r"photoshop|gimp|faceapp|facetune|snapseed|picsart|lightroom|affinity|canva", re.I)


class MediaModels:
    """Loads each model once, on first use."""

    def __init__(self):
        self._lock = threading.Lock()
        self._loaded = {}

    @staticmethod
    def files(model_dir):
        return {
            FACE: [os.path.join(model_dir, "face_forgery", "model.torchscript")],
            AI: [os.path.join(model_dir, "ai_image", f) for f in ("config.json", "model.safetensors")],
            "yunet": [os.path.join(model_dir, "yunet", "face_detection_yunet_2023mar.onnx")],
        }

    def get(self, name, model_dir):
        with self._lock:
            if name in self._loaded:
                return self._loaded[name]
            paths = self.files(model_dir)[name]
            if not all(os.path.exists(p) for p in paths):
                raise Unavailable(f"The {name} model is not installed. Run: python scripts/download_models.py")
            try:
                self._loaded[name] = self._load(name, paths)
            except Exception as exc:
                raise Unavailable(f"The {name} model could not be loaded: {exc}") from exc
            return self._loaded[name]

    @staticmethod
    def _load(name, paths):
        if name == "yunet":
            with open(paths[0], "rb") as fh:  # read here so non-ASCII folders work on Windows
                buf = np.frombuffer(fh.read(), np.uint8)
            return cv2.FaceDetectorYN.create("onnx", buf, np.empty(0, np.uint8), (320, 320), 0.75, 0.3, 200)
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        if name == FACE:
            from .face_model import load
            return load(paths[0]).to(device)
        from transformers import AutoModelForImageClassification
        model = AutoModelForImageClassification.from_pretrained(os.path.dirname(paths[0]), local_files_only=True)
        if model.config.id2label != {0: "artificial", 1: "real"}:
            raise RuntimeError("unexpected label order")
        return model.float().to(device).eval()


models = MediaModels()


# ---------------------------------------------------------------- faces

def _template(size=CROP, scale=1.3):
    """Five-point face template with the DeepfakeBench margin the model was trained on."""
    pts = np.array([[30.2946, 51.6963], [65.5318, 51.5014], [48.0252, 71.7366],
                    [33.5493, 92.3655], [62.7299, 92.2041]], np.float32)
    pts[:, 0] += 8.0
    pts *= size / 112.0
    margin = size * (scale - 1) / 2
    return (pts + margin) * size / (size + 2 * margin)


TEMPLATE = _template()


def find_faces(bgr, model_dir):
    """Return faces, largest first, as {box, landmarks} in full-size pixel coordinates."""
    detector = models.get("yunet", model_dir)
    h, w = bgr.shape[:2]
    ratio = min(1.0, 1024 / max(h, w))
    small = cv2.resize(bgr, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA) if ratio < 1 else bgr
    detector.setInputSize((small.shape[1], small.shape[0]))
    _, found = detector.detect(small)
    faces = []
    for row in found if found is not None else []:
        x, y, fw, fh = (row[:4] / ratio).tolist()
        if min(fw, fh) < MIN_FACE:
            continue
        faces.append({"box": [x, y, fw, fh], "landmarks": (row[4:14] / ratio).reshape(5, 2).astype(np.float32)})
    faces.sort(key=lambda f: f["box"][2] * f["box"][3], reverse=True)
    return faces[:MAX_FACES]


def align(bgr, landmarks):
    """Crop a face the way the training data was cropped. Returns (crop, matrix)."""
    matrix, _ = cv2.estimateAffinePartial2D(landmarks, TEMPLATE, method=cv2.LMEDS)
    if matrix is None:
        return None, None
    return cv2.warpAffine(bgr, matrix, (CROP, CROP), flags=cv2.INTER_LINEAR), matrix


# ---------------------------------------------------------------- scoring

def _tensor(rgb_images, mean=CLIP_MEAN, std=CLIP_STD):
    import torch
    arr = np.stack([(im.astype(np.float32) / 255 - mean) / std for im in rgb_images])
    return torch.from_numpy(arr.transpose(0, 3, 1, 2))


def _batched(run, tensors, size=8):
    import torch
    out = []
    with torch.inference_mode():
        for i in range(0, len(tensors), size):
            out.append(run(tensors[i:i + size]).float().cpu())
    return torch.cat(out).numpy()


def score_faces(crops_bgr, model_dir):
    """Probability of manipulation for each aligned face crop."""
    model = models.get(FACE, model_dir)
    device = next(model.parameters()).device
    rgb = [np.asarray(Image.fromarray(c[:, :, ::-1]).resize((224, 224), Image.BICUBIC)) for c in crops_bgr]
    return _batched(lambda t: model(t.to(device)).softmax(dim=1)[:, 1], _tensor(rgb))


def ai_input(bgr):
    """The whole picture at 256 x 256, as in the model's published preprocessor."""
    return np.asarray(Image.fromarray(bgr[:, :, ::-1]).resize((CROP, CROP), Image.BICUBIC))


def score_ai(inputs_rgb, model_dir):
    """Probability that each prepared picture came from a generator."""
    model = models.get(AI, model_dir)
    device = next(model.parameters()).device
    return _batched(lambda t: model(pixel_values=t.to(device)).logits.softmax(dim=1)[:, 0],
                    _tensor(inputs_rgb, IMAGENET_MEAN, IMAGENET_STD))


def occlusion_map(crop, scorer, base, grid=5):
    """How much the score falls when each part of the picture is blurred out."""
    size = crop.shape[0]
    blurred = cv2.GaussianBlur(crop, (0, 0), size / 14)
    centres = np.linspace(size / (2 * grid), size - size / (2 * grid), grid)
    half = size / grid * 0.75
    variants = []
    for cy in centres:
        for cx in centres:
            copy = crop.copy()
            y0, y1 = int(max(0, cy - half)), int(min(size, cy + half))
            x0, x1 = int(max(0, cx - half)), int(min(size, cx + half))
            copy[y0:y1, x0:x1] = blurred[y0:y1, x0:x1]
            variants.append(copy)
    drop = np.clip(base - scorer(variants), 0, None).reshape(grid, grid)
    return drop if drop.max() >= 0.02 else None  # nothing local stands out


FACE_ROWS = ["the forehead and hairline", "the eyes and brows", "the nose and cheeks",
             "the mouth", "the chin and jaw line"]


# ---------------------------------------------------------------- metadata

def read_metadata(path):
    """Facts stored in the file itself. Absence proves nothing, since most sites strip them."""
    notes, generator, editor, camera = [], None, None, None
    with Image.open(path) as image:
        exif = image.getexif()
        tags = {ExifTags.TAGS.get(k, k): str(v) for k, v in exif.items()}
        text = " ".join(f"{k}={v}" for k, v in image.info.items() if isinstance(v, str))
        if {"parameters", "prompt", "workflow"} & set(image.info):
            generator = "generation settings embedded in the file"
    with open(path, "rb") as fh:
        head = fh.read(2**20)
    xmp = b" ".join(re.findall(rb"<x:xmpmeta.*?</x:xmpmeta>", head, re.S)).decode("utf-8", "ignore")
    declared = " ".join([tags.get("Software", ""), tags.get("ImageDescription", ""), text, xmp])
    match = GENERATOR_TAGS.search(declared)
    if match:
        generator = match.group(0)
    elif b"trainedAlgorithmicMedia" in head:
        generator = "content credentials that declare AI generation"
    match = EDITOR_TAGS.search(declared)
    if match:
        editor = match.group(0)
    if tags.get("Make") or tags.get("Model"):
        camera = " ".join(filter(None, [tags.get("Make"), tags.get("Model")])).replace("\x00", "").strip()
    if generator:
        notes.append(f"The file declares an AI generator: {generator}.")
    if editor:
        notes.append(f"The file was saved with editing software: {editor}. Ordinary edits also leave this trace.")
    if camera:
        notes.append(f"The file names a camera: {camera}. This field can be forged.")
    if not notes:
        notes.append("The file holds no origin details. Most websites and chat apps remove them.")
    return {"generator": generator, "editor": editor, "camera": camera, "notes": notes}


# ---------------------------------------------------------------- output picture

def annotate(bgr, faces, heat, out_path):
    """Draw face boxes, and the heat map if there is one, on a copy of the picture."""
    canvas = bgr.copy()
    h, w = canvas.shape[:2]
    if heat is not None:
        grid, to_full = heat
        mask = cv2.resize((grid / grid.max()).astype(np.float32), (CROP, CROP), interpolation=cv2.INTER_CUBIC)
        mask = cv2.warpAffine(np.clip(mask, 0, 1), to_full, (w, h))[..., None] * 0.65
        canvas = (canvas * (1 - mask) + np.array([196, 31, 122], np.float32) * mask).astype(np.uint8)
    line = max(2, round(max(h, w) / 400))
    for i, face in enumerate(faces, 1):
        x, y, fw, fh = map(int, face["box"])
        cv2.rectangle(canvas, (x, y), (x + fw, y + fh), (255, 123, 61), line)
        cv2.putText(canvas, str(i), (x + 2 * line, y + 12 * line), cv2.FONT_HERSHEY_SIMPLEX,
                    line * 0.45, (255, 255, 255), line, cv2.LINE_AA)
    ratio = min(1.0, 1600 / max(h, w))
    if ratio < 1:
        canvas = cv2.resize(canvas, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if ok:
        data.tofile(out_path)
    return ok


# ---------------------------------------------------------------- verdict

def decide(forgery, ai, declared_generator=None, short_edge=1000, video=False):
    """Turn model scores into a label. Pure function, so it can be tested on its own.

    forgery and ai are probabilities, or None when that model did not run.
    Returns (verdict, confidence or None, reason).
    """
    if declared_generator:
        return "manipulated", CONFIDENCE_CAP, "The file's own metadata says it was made with an AI generator."
    if short_edge < 160:
        return "inconclusive", None, "The picture is too small for a dependable reading."
    # The generator model was trained on stills, so on video frames it can raise doubt but not decide.
    ai_effective = min(ai, HIGH - 0.01) if video and ai is not None else ai
    scores = [(s, n) for s, n in ((forgery, "forgery"), (ai_effective, "ai")) if s is not None]
    if not scores:
        return "inconclusive", None, "No detector could score this file."
    top, source = max(scores)
    reason = {
        "forgery": "The face manipulation model found patterns it associates with swapped or re-animated faces.",
        "ai": "The generator model found patterns it associates with AI-generated pictures.",
    }[source]
    if top >= HIGH:
        return "manipulated", min(top, CONFIDENCE_CAP), reason
    if top >= LOW:
        return "suspicious", max(top, 1 - top), reason + " The signal is not strong enough to call."
    if forgery is None and video:
        return "inconclusive", None, "No face was large and clear enough to score, and no detector covers the rest of a video."
    # Without a face only one detector looked at the file, so the claim is weaker.
    cap = CONFIDENCE_CAP if forgery is not None and ai is not None else 0.80
    return "authentic", min(1 - top, cap), "No detector found signs of manipulation."


# ---------------------------------------------------------------- entry points

def load_image(path, max_pixels):
    try:
        with Image.open(path) as image:
            if image.width * image.height > max_pixels:
                raise AnalysisError("The picture has too many pixels to analyse. Resize it and try again.")
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            return np.asarray(rgb)[:, :, ::-1].copy()
    except AnalysisError:
        raise
    except Exception as exc:
        raise AnalysisError("The picture could not be opened. It may be damaged.") from exc


def analyse_image(path, cfg, out_path, progress):
    model_dir = cfg["MODEL_DIR"]
    bgr = load_image(path, cfg["MAX_IMAGE_PIXELS"])
    h, w = bgr.shape[:2]
    meta = read_metadata(path)
    missing, faces, face_scores, ai_score, heat, region = [], [], [], None, None, None

    progress(15, "Looking for faces")
    try:
        faces = find_faces(bgr, model_dir)
        crops = [align(bgr, f["landmarks"])[0] for f in faces]
        faces = [f for f, c in zip(faces, crops) if c is not None]
        crops = [c for c in crops if c is not None]
        if crops:
            progress(30, "Checking faces for manipulation")
            face_scores = score_faces(crops, model_dir).tolist()
    except Unavailable as exc:
        missing.append(str(exc))

    progress(55, "Checking for AI generation")
    prepared = None
    try:
        prepared = ai_input(bgr)
        ai_score = float(score_ai([prepared], model_dir)[0])
    except Unavailable as exc:
        missing.append(str(exc))
    if ai_score is None and not face_scores:
        raise Unavailable(" ".join(missing) or "No detector could run.")

    forgery = max(face_scores) if face_scores else None
    if max(forgery or 0, ai_score or 0) >= LOW:
        progress(75, "Locating the areas that drove the score")
        if (forgery or 0) >= (ai_score or 0):
            i = int(np.argmax(face_scores))
            aligned, matrix = align(bgr, faces[i]["landmarks"])
            grid = occlusion_map(aligned, lambda v: score_faces(v, model_dir), forgery)
            if grid is not None:
                heat = (grid, cv2.invertAffineTransform(matrix))
                region = f"The score for face {i + 1} depended most on {FACE_ROWS[int(grid.sum(axis=1).argmax())]}."
        else:
            grid = occlusion_map(prepared, lambda v: score_ai(v, model_dir), ai_score, grid=3)
            if grid is not None:
                heat = (grid, np.array([[w / CROP, 0, 0], [0, h / CROP, 0]], np.float32))
                region = "The shaded areas contributed most to the AI-generation score."
        if region is None:
            region = "No single area stood out. The signal is spread across the picture."

    progress(92, "Writing the report")
    verdict, confidence, reason = decide(forgery, ai_score, meta["generator"], min(h, w))
    has_picture = annotate(bgr, faces, heat, out_path)
    if verdict == "authentic" and forgery is None:
        limits = TOO_SMALL + " Only the AI-generation check applies, so edits to an ordinary photo can go unnoticed."
    elif not face_scores and not missing:
        limits = TOO_SMALL
    else:
        limits = None
    return {
        "verdict": verdict, "confidence": confidence, "summary": reason,
        "forgery_score": forgery, "ai_image_score": ai_score,
        "faces_found": len(faces), "frames_analysed": 1, "annotated": has_picture,
        "details": {
            "faces": [{"box": [round(v) for v in f["box"]], "score": s} for f, s in zip(faces, face_scores)],
            "metadata": meta, "region": region, "heat_map": heat is not None,
            "limits": limits, "missing": missing, "width": w, "height": h,
        },
    }


def sample_frames(path, count):
    """Yield (seconds, frame) at even intervals across the video."""
    cap = cv2.VideoCapture(path)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or total < 1:
            raise AnalysisError("The video could not be read. It may be damaged or use an unsupported codec.")
        got = 0
        for index in np.unique(np.linspace(0, total - 1, count + 2)[1:-1].astype(int)):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, frame = cap.read()
            if ok:
                got += 1
                yield index / fps, frame
        if not got:
            raise AnalysisError("No frame could be read from the video.")
    finally:
        cap.release()


def group_people(per_frame):
    """Follow each face across the sampled frames by position.

    Returns lists of (frame index, face index). Scoring people separately matters:
    taking the highest face in every frame would push the average up.
    """
    people = []
    for i, faces in enumerate(per_frame):
        taken = set()
        for j, face in enumerate(faces):
            x, y, w, h = face["box"]
            centre = np.array([x + w / 2, y + h / 2])
            near = [(np.linalg.norm(centre - p["centre"]), k) for k, p in enumerate(people) if k not in taken]
            distance, k = min(near, default=(np.inf, None))
            if distance > 1.2 * w:
                k = len(people)
                people.append({"seen": []})
            people[k]["seen"].append((i, j))
            people[k]["centre"] = centre
            taken.add(k)
    return [p["seen"] for p in people]


def analyse_video(path, cfg, out_path, progress):
    model_dir = cfg["MODEL_DIR"]
    progress(10, "Extracting frames")
    frames = list(sample_frames(path, cfg["VIDEO_FRAMES"]))
    h, w = frames[0][1].shape[:2]
    missing, per_frame, scores = [], [], {}

    progress(20, "Looking for faces in each frame")
    try:
        keys, crops = [], []
        for i, (_, frame) in enumerate(frames):
            per_frame.append(find_faces(frame, model_dir)[:2])
            for j, face in enumerate(per_frame[i]):
                crop, _matrix = align(frame, face["landmarks"])
                if crop is not None:
                    keys.append((i, j))
                    crops.append(crop)
        for start in range(0, len(crops), 4):
            progress(30 + int(45 * start / len(crops)), "Checking faces for manipulation")
            scores.update(zip(keys[start:start + 4], score_faces(crops[start:start + 4], model_dir).tolist()))
    except Unavailable as exc:
        missing.append(str(exc))
        per_frame, scores = [[] for _ in frames], {}

    progress(80, "Checking frames for AI generation")
    ai_score = None
    try:
        picks = frames[::max(1, len(frames) // 4)][:4]
        ai_score = float(np.median(score_ai([ai_input(f) for _, f in picks], model_dir)))
    except Unavailable as exc:
        missing.append(str(exc))
    if ai_score is None and not scores:
        raise Unavailable(" ".join(missing) or "No detector could run.")

    # Averaging frame scores is how the face model was evaluated on video.
    averages = []
    for seen in group_people(per_frame):
        seen = [k for k in seen if k in scores]
        if len(seen) >= 3:
            averages.append((float(np.mean([scores[k] for k in seen])), {k[0]: scores[k] for k in seen}))
    forgery, by_frame = max(averages, key=lambda a: a[0], default=(None, {}))
    timeline = [{"t": round(float(seconds), 2), "score": by_frame.get(i)} for i, (seconds, _) in enumerate(frames)]

    progress(92, "Writing the report")
    verdict, confidence, reason = decide(forgery, ai_score, None, min(h, w), video=True)
    best = max(by_frame, key=by_frame.get) if by_frame else max(range(len(frames)), key=lambda i: len(per_frame[i]))
    has_picture = annotate(frames[best][1], per_frame[best], None, out_path)
    region = None
    if forgery is not None:
        high = sum(v >= HIGH for v in by_frame.values())
        who = "the person with the highest average" if len(averages) > 1 else "the face"
        region = f"{high} of {len(by_frame)} frames scored high for {who}. The picture shows the highest frame, at {timeline[best]['t']:.1f} s."
    limits = None
    if scores and forgery is None:
        limits = "No face could be followed through three or more sampled frames, which is too few to score the video."
    elif not scores:
        limits = TOO_SMALL
    return {
        "verdict": verdict, "confidence": confidence, "summary": reason,
        "forgery_score": forgery, "ai_image_score": ai_score,
        "faces_found": max(map(len, per_frame), default=0), "frames_analysed": len(frames),
        "annotated": has_picture,
        "details": {"faces": [], "timeline": timeline, "metadata": None, "region": region, "heat_map": False,
                    "limits": limits, "missing": missing, "width": w, "height": h},
    }
