"""Nudity Scanner API — local AI image moderation microservice.

Run:
    uvicorn app:app --host 0.0.0.0 --port 8000

Endpoint:
    POST /scan        -> single image (multipart field "file")
    POST /scan/batch  -> up to 20 images (multipart field "files")

Every scan returns exactly one of three statuses:
    "safe" | "manual_review" | "reject"
"""

import io
import os

os.environ.setdefault("OPENNSFW2_KERAS", "tf-keras")

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

import numpy as np
import opennsfw2 as n2
import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from nudenet import NudeDetector
from PIL import Image, UnidentifiedImageError

HIGH_RISK_LABELS = {
    "FEMALE_GENITALIA_EXPOSED",
    "MALE_GENITALIA_EXPOSED",
    "FEMALE_BREAST_EXPOSED",
    "ANUS_EXPOSED",
    "BUTTOCKS_EXPOSED",
}

MODERATE_LABELS = {
    "FEMALE_BREAST_COVERED",
    "BUTTOCKS_COVERED",
    "BELLY_EXPOSED",
    "ARMPITS_EXPOSED",
}

NSFW_REJECT_THRESHOLD = 0.85
NSFW_REVIEW_THRESHOLD = 0.50
NUDE_REJECT_THRESHOLD = 0.65
NUDE_REVIEW_THRESHOLD = 0.40

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_BATCH_FILES = 20

STATUS_SAFE = "safe"
STATUS_MANUAL_REVIEW = "manual_review"
STATUS_REJECT = "reject"

models = {}


def predict_nsfw_scores(paths):
    """Return OpenNSFW2 NSFW probabilities for a list of image paths.

    tf-keras 2.22 runs single-sample inference (batch dim 1) 15-40 s per call,
    while a batch of 2+ takes ~0.25 s. So we preprocess ourselves and always
    predict with batch dim >= 2: a single image is duplicated and only the
    first row is kept. BatchNorm inference is per-sample, so results are
    identical either way.
    """
    images = []
    for path in paths:
        with Image.open(path) as image:
            images.append(n2.preprocess_image(image, n2.Preprocessing.YAHOO))

    batch = np.stack(images).astype("float32")
    if batch.shape[0] == 1:
        batch = np.concatenate([batch, batch], axis=0)

    predictions = models["nsfw"].predict(batch, verbose=0)
    return [float(row[1]) for row in predictions[: len(paths)]]


@asynccontextmanager
async def lifespan(_app):
    models["nude"] = NudeDetector()
    models["nsfw"] = n2.make_open_nsfw_model()
    yield
    models.clear()


app = FastAPI(
    title="Nudity Scanner API",
    description=(
        "Local AI image moderation microservice. "
        "Returns safe / manual_review / reject for every scanned image."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def classify(detections):
    """Split NudeNet detections into high-risk and moderate-risk lists."""
    high_risk = []
    moderate_risk = []

    for item in detections:
        label = item["class"]
        score = float(item["score"])

        if label in HIGH_RISK_LABELS and score >= NUDE_REVIEW_THRESHOLD:
            high_risk.append(item)
        elif label in MODERATE_LABELS and score >= NUDE_REVIEW_THRESHOLD:
            moderate_risk.append(item)

    return high_risk, moderate_risk


def decide(nsfw_score, high_risk, moderate_risk):
    """Return (decision, status) where status is one of the three API values."""
    if (
        any(float(x["score"]) >= NUDE_REJECT_THRESHOLD for x in high_risk)
        or nsfw_score >= NSFW_REJECT_THRESHOLD
    ):
        return "NSFW / NUDITY DETECTED", STATUS_REJECT

    if high_risk or moderate_risk or nsfw_score >= NSFW_REVIEW_THRESHOLD:
        return "POSSIBLE NSFW CONTENT", STATUS_MANUAL_REVIEW

    return "NO STRONG NUDITY SIGNAL", STATUS_SAFE


def summarize(items):
    """Convert raw NudeNet detections into a clean JSON-friendly list."""
    return [
        {
            "label": item["class"],
            "score": round(float(item["score"]), 4),
            "box": [int(v) for v in item.get("box", [])],
        }
        for item in sorted(items, key=lambda x: float(x["score"]), reverse=True)
    ]


@app.post("/scan")
def scan(file: UploadFile = File(...)):
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image too large (max 10 MB).")

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="File must be an image.")

    suffix = Path(file.filename or "upload.jpg").suffix or ".jpg"
    tmp_path = None

    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)

        nsfw_score = predict_nsfw_scores([tmp_path])[0]
        detections = models["nude"].detect(str(tmp_path))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Scan failed: {error}")
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    high_risk, moderate_risk = classify(detections)
    decision, status = decide(nsfw_score, high_risk, moderate_risk)

    return {
        "status": status,
        "decision": decision,
        "nsfw_score": round(nsfw_score, 4),
        "high_risk": summarize(high_risk),
        "moderate": summarize(moderate_risk),
        "detections": summarize(detections),
    }


@app.post("/scan/batch")
def scan_batch(files: List[UploadFile] = File(...)):
    if len(files) > MAX_BATCH_FILES:
        raise HTTPException(
            status_code=413,
            detail=f"Too many files (max {MAX_BATCH_FILES}).",
        )

    uploads = []
    for file in files:
        data = file.file.read()
        if not data:
            raise HTTPException(
                status_code=400,
                detail=f"Uploaded file is empty: {file.filename}",
            )
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Image too large (max 10 MB): {file.filename}",
            )
        try:
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
        except (UnidentifiedImageError, OSError):
            raise HTTPException(
                status_code=400,
                detail=f"File must be an image: {file.filename}",
            )
        uploads.append((file.filename or "upload.jpg", data))

    tmp_paths = []
    try:
        for filename, data in uploads:
            suffix = Path(filename).suffix or ".jpg"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(data)
            tmp_paths.append(Path(tmp.name))

        scores = predict_nsfw_scores(tmp_paths)

        results = []
        for (filename, _), tmp_path, nsfw_score in zip(uploads, tmp_paths, scores):
            detections = models["nude"].detect(str(tmp_path))
            high_risk, moderate_risk = classify(detections)
            decision, status = decide(nsfw_score, high_risk, moderate_risk)
            results.append(
                {
                    "filename": filename,
                    "status": status,
                    "decision": decision,
                    "nsfw_score": round(nsfw_score, 4),
                    "high_risk": summarize(high_risk),
                    "moderate": summarize(moderate_risk),
                    "detections": summarize(detections),
                }
            )
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Scan failed: {error}")
    finally:
        for tmp_path in tmp_paths:
            tmp_path.unlink(missing_ok=True)

    return {"count": len(results), "results": results}


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000)
