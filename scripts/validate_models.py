"""Score a labelled folder of pictures with the image detectors.

    python scripts/validate_models.py FOLDER

FOLDER must contain two subfolders, real/ and fake/. Use it to see how the
detectors do on your own pictures before you trust the score bands in media.py.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from truthlens.config import Config  # noqa: E402
from truthlens.services import media  # noqa: E402


def main(folder):
    right = total = 0
    for label in ("real", "fake"):
        base = os.path.join(folder, label)
        for name in sorted(os.listdir(base)):
            start = time.time()
            bgr = media.load_image(os.path.join(base, name), Config.MAX_IMAGE_PIXELS)
            faces = media.find_faces(bgr, Config.MODEL_DIR)
            crops = [c for c in (media.align(bgr, f["landmarks"])[0] for f in faces) if c is not None]
            face = float(max(media.score_faces(crops, Config.MODEL_DIR))) if crops else None
            ai = float(media.score_ai([media.ai_input(bgr)], Config.MODEL_DIR)[0])
            verdict, _, _ = media.decide(face, ai, None, min(bgr.shape[:2]))
            ok = verdict == ("authentic" if label == "real" else "manipulated")
            right, total = right + ok, total + 1
            shown = "  n/a" if face is None else f"{face:.3f}"
            print(f"{label:5} {name[:44]:44} faces={len(crops)} face={shown} ai={ai:.3f} "
                  f"{verdict:13} {time.time() - start:.1f}s", flush=True)
    print(f"{right} of {total} clearly labelled as expected")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
