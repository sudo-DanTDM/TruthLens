"""Download the pretrained models (about 2.4 GB) into models/.

    python scripts/download_models.py

Versions are pinned. Files that are already complete are skipped.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from truthlens.config import Config  # noqa: E402

HF = "https://huggingface.co/{repo}/resolve/{rev}/{file}"
MODELS = {
    "face_forgery": ("yermandy/deepfake-detection", "9a6857ec642deb57373c5437be803a199468b8c6", ["model.torchscript"]),
    "ai_image": ("haywoodsloan/ai-image-detector-deploy", "4ae1822603cb1ec980c217cfde1ef1b8e0477a16",
                 ["config.json", "model.safetensors"]),
    "news": ("jy46604790/Fake-News-Bert-Detect", "8b42d870a3afb7f3bc683a7df73436137fce670a",
             ["config.json", "merges.txt", "vocab.json", "tokenizer_config.json", "special_tokens_map.json", "pytorch_model.bin"]),
    "nli": ("cross-encoder/nli-deberta-v3-small", "fa2804872c3b4bd748f38c0185cc85775361e735",
            ["config.json", "spm.model", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
             "added_tokens.json", "model.safetensors"]),
}
YUNET = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"


def fetch(url, path):
    name = os.path.relpath(path, Config.MODEL_DIR)
    if os.path.exists(path):
        return f"already there  {name}"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part"
    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        expected, size = int(resp.headers.get("Content-Length", 0)), 0
        with open(part, "wb") as fh:
            for chunk in resp.iter_content(2**20):
                fh.write(chunk)
                size += len(chunk)
    if expected and "Content-Encoding" not in resp.headers and size != expected:
        raise OSError(f"{name} is incomplete. Run the script again.")
    os.replace(part, path)  # a file only gets its final name when it is complete
    return f"downloaded     {name} ({size / 2**20:.1f} MB)"


def main():
    jobs = [(HF.format(repo=repo, rev=rev, file=f), os.path.join(Config.MODEL_DIR, folder, f))
            for folder, (repo, rev, files) in MODELS.items() for f in files]
    jobs.append((YUNET, os.path.join(Config.MODEL_DIR, "yunet", "face_detection_yunet_2023mar.onnx")))
    failed = 0
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(fetch, *j) for j in jobs]:
            try:
                print(job.result(), flush=True)
            except Exception as exc:
                failed += 1
                print(f"FAILED         {exc}", flush=True)
    if failed:
        sys.exit(f"{failed} file(s) failed. Run the script again to retry them.")
    print("All models are ready.")


if __name__ == "__main__":
    main()
