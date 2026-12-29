# TruthLens: Deepfake & Fake News Detector

A full-stack website that checks pictures, videos and news stories for signs of manipulation.
It uses real pretrained models and live sources. When a model or source is missing it says so. It never makes up a result.

## Run on localhost

After the one-time [set up](#set-up), start the site from the project folder:

```powershell
.\.venv\Scripts\python run.py
```

Then open **http://localhost:5000**. Press Ctrl+C in the terminal to stop it.

## What it does

- **Media check.** JPG, PNG and MP4. OpenCV finds and aligns faces and samples 16 video frames. One model scores each face for swapping or re-animation, another judges whether the picture came from an AI generator.
- **News check.** A headline, article or link. It picks out up to three claims, searches fact-checkers, established outlets and Wikipedia, and uses a language model to say whether each source contradicts or supports the claim. It also highlights misleading wording.
- **Results.** Four labels: Likely Authentic, Suspicious, Likely Manipulated / Misleading, Inconclusive. Confidence is capped at 95%, and Inconclusive has no score.
- **Dashboards.** Each user sees their history, uploads and charts. Administrators manage users, reports and all history.

## Set up

You need Python 3.11 to 3.13 (3.13 was tested), about 5 GB of disk space and 8 GB of memory.

Windows PowerShell:

```powershell
git clone https://github.com/sudo-DanTDM/TruthLens.git
cd TruthLens
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python scripts\download_models.py
.\.venv\Scripts\python -m flask --app run create-admin you@example.com
.\.venv\Scripts\python run.py
```

macOS or Linux: use `python3 -m venv .venv` and `.venv/bin/python` in place of `.\.venv\Scripts\python`.

Open http://localhost:5000. Files to try are in `sample_data/`.

### Optional settings

Copy `.env.example` to `.env`.

| Setting | Purpose |
|---|---|
| `GOOGLE_FACTCHECK_API_KEY` | Adds published ratings such as "False" or "Half true". Free: create a key at console.cloud.google.com and enable "Fact Check Tools API". Without it that source shows as unavailable. |
| `DATABASE_URL` | Uses MySQL in place of SQLite. The file shows the format. MySQL has not been tested. |
| `ENABLE_GOOGLE_NEWS` | Set to 0 for commercial use. The Google News feed is licensed for personal, non-commercial use only. |
| `SECRET_KEY`, `SESSION_COOKIE_SECURE` | Set both when you deploy over HTTPS. |

**Speed.** On a 4-core laptop a picture takes 5 to 40 seconds and a video one to two minutes. With an NVIDIA card, install the CUDA build and the app uses it by itself:
`pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu126`

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

The tests cover accounts, access control, uploads, decision rules and the "never make up a result" rule. They do not load the models.
To see how the picture models do on your own files, put them in `real/` and `fake/` folders and run `scripts\validate_models.py FOLDER`.

## Structure

```
run.py                     starts the server
requirements.txt
.env.example               settings
truthlens/
  __init__.py              app factory, security headers, error pages
  config.py  models.py     settings and database tables
  cli.py                   create-admin command
  routes/                  pages, auth, api, admin
  services/
    media.py               faces, frames, scoring, heat map, media verdict
    face_model.py          rebuilds the published face model
    news.py                claims, evidence, news verdict
    sources.py             Google Fact Check, Google News, Wikipedia
    language.py            misleading-language rules, claim selection
    fetcher.py             opens article links safely
    uploads.py  jobs.py  advice.py
  templates/  static/      HTML, CSS, JavaScript, icons, font
scripts/                   download_models.py, validate_models.py
tests/   sample_data/
models/                    downloaded, not in version control
instance/                  database, uploads, secret key (created on first run)
```

### Database tables

`users`, `admins`, `uploaded_media`, `deepfake_results`, `news_articles`, `fake_news_results`, `analysis_history`, `reports`

### API

All calls need a logged-in session. Calls that change something also need the `X-CSRFToken` header.

| Method and path | Purpose |
|---|---|
| `POST /api/analyses/media` | Upload a file (`file`). Returns an id. |
| `POST /api/analyses/news` | JSON with `headline`, `text` or `url`. Returns an id. |
| `GET /api/analyses/<id>` | Progress, then the full result |
| `GET /api/analyses`, `GET /api/dashboard` | History and statistics |
| `DELETE /api/analyses/<id>`, `POST /api/analyses/<id>/report` | Delete or report |
| `/api/admin/...` | Overview, users, analyses, reports (administrators) |

## Models

| Job | Model | Licence |
|---|---|---|
| Face manipulation | [yermandy/deepfake-detection](https://huggingface.co/yermandy/deepfake-detection), CLIP ViT-L/14, [arXiv 2503.19683](https://arxiv.org/abs/2503.19683) | MIT |
| AI-generated picture | [haywoodsloan/ai-image-detector-deploy](https://huggingface.co/haywoodsloan/ai-image-detector-deploy), SwinV2 | Apache-2.0 |
| Writing style | [jy46604790/Fake-News-Bert-Detect](https://huggingface.co/jy46604790/Fake-News-Bert-Detect), RoBERTa | Apache-2.0 |
| Claim against source | [cross-encoder/nli-deberta-v3-small](https://huggingface.co/cross-encoder/nli-deberta-v3-small) | Apache-2.0 |
| Face detection | [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), OpenCV | MIT |

## Known limits

These came up while testing the app. The samples were small, so they show the kind of error to expect, not an accuracy rate.

- **Faces.** Of six face-swap or re-animation research images, five were flagged and one was missed. Of six genuine video frames from the same sets, one was wrongly flagged and three came out as Suspicious.
- **Small faces.** Genuine faces under about 100 pixels wide scored like fakes, so faces under 96 pixels are not scored. A genuine wide shot of four people still came out as Suspicious.
- **AI pictures.** 31 of 32 real photos were scored correctly and one was a false alarm. All four AI-generated pictures scored above 0.4, three of them above 0.9.
- **AI-generated video** without a face swap is not really covered. The picture model only raises doubt on video.
- **Writing style.** A false story written in a calm tone fooled the style model, so style alone can never give the strongest label.
- **News.** English only. Very recent or local stories often come back as Inconclusive.

## Before you put it on the internet

Serve it over HTTPS behind a reverse proxy, set `SECRET_KEY` and `SESSION_COOKIE_SECURE=1`, and run one process, because the job queue and rate limits live in memory. Behind a proxy, add Werkzeug's `ProxyFix` so rate limits see the visitor's address.
